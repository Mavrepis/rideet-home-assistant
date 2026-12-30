"""Simulate Firestore, including overlapping edits and a large shared array."""

import copy
from unittest.mock import AsyncMock

import pytest

from custom_components.rideet.api import ApiError, RideetClient
from custom_components.rideet.maintenance import (
    EVENTS,
    ROOT,
    Maintenance,
    MaintenanceError,
    completion_write,
    create_writes,
    encode,
    index_events,
    mileage,
)
from custom_components.rideet.models import decode_firestore

from .conftest import AUTH
from .test_panel import setup_entry

ROOT_PATH = ROOT + AUTH["uid"] + "/garage/bike/"
DATE = "2025-01-02T03:04:05Z"


def event(i, **extra):
    return encode(
        {
            "id_maintenance_event": i,
            "service_interval_id": "rule",
            "description": "Example",
            "is_done": False,
            "service_kms": 1000 + i,
            "is_mileage": True,
            "done_timestamp": None,
            "notes": "private",
            **extra,
        }
    )


def cloud(client, registered=None):
    doc = {
        "name": ROOT_PATH + EVENTS,
        "updateTime": DATE,
        "fields": {"events": {"arrayValue": {"values": [event(1), event(2)]}}},
    }

    async def get(path, params=None):
        if path == "garage":
            return {
                "documents": [
                    {
                        "name": ROOT_PATH[:-1],
                        "fields": {
                            "id_user_garage": encode(101),
                            "total_km": encode(1000),
                            **(
                                {"registration_timestamp": {"timestampValue": registered}}
                                if registered
                                else {}
                            ),
                        },
                    }
                ]
            }
        if path == "garage/bike/" + EVENTS:
            return doc
        if path == "garage/bike/manual-maintenance-intervals":
            return {
                "documents": [
                    {
                        "name": ROOT_PATH + "manual-maintenance-intervals/rule",
                        "updateTime": DATE,
                        "fields": {
                            "service_interval_id": encode("rule"),
                            "repeat_kms": encode(500),
                        },
                    }
                ]
            }
        assert path == "garage/bike/dashboard/dashboard"
        return {"fields": {"tot_distance_m": encode(300100)}}

    client.async_document.side_effect = get
    client.async_garage_data.return_value = {
        "garage": [{"id_user_garage": 101, "id_rideet_box": 5}],
        "garage_km_revision": [],
    }
    return doc


def test_completion_preserves_exact_typed_data():
    raw = [event(i) for i in range(1100)]
    raw[3]["mapValue"]["fields"]["attachments"] = {
        "arrayValue": {"values": [encode({"id": "private"})]}
    }
    before = copy.deepcopy(raw)
    write = completion_write(ROOT_PATH, DATE, raw, index_events(raw), 3, 2000, DATE)
    assert write["currentDocument"] == {"updateTime": DATE}
    assert write["updateMask"] == {"fieldPaths": ["events"]}
    assert before == raw
    changed = write["update"]["fields"]["events"]["arrayValue"]["values"]
    assert [i for i in range(len(raw)) if raw[i] != changed[i]] == [3]
    assert decode_firestore(changed[3]) == {
        **decode_firestore(raw[3]),
        "is_done": True,
        "done_kms": 2000,
        "done_timestamp": "2025-01-02T03:04:05+00:00",
    }


@pytest.mark.parametrize(
    "extra", [{"is_done": True}, {"done_kms": 0}, {"done_timestamp": DATE}, {"is_skipped": True}]
)
def test_completion_refuses_existing_data(extra):
    raw = [event(2, **extra)]
    with pytest.raises(MaintenanceError):
        completion_write(ROOT_PATH, DATE, raw, index_events(raw), 2, 999, DATE)


def test_create_is_append_only():
    rows = index_events([event(7), event(2)])
    writes, key = create_writes(ROOT_PATH, DATE, rows, {}, "Test", 499100, 500)
    rule, append = writes
    assert rule["currentDocument"] == {"exists": False}
    assert rule["update"]["name"].endswith("/" + key)
    assert append["currentDocument"] == {"updateTime": DATE} and "update" not in append
    events = [
        decode_firestore(v)
        for v in append["transform"]["fieldTransforms"][0]["appendMissingElements"]["values"]
    ]
    assert [(e["id_maintenance_event"], e["service_kms"]) for e in events] == [
        (8, 499100),
        (9, 499600),
        (10, 500100),
    ]
    assert all(e["service_interval_id"] == key for e in events)
    with pytest.raises(MaintenanceError):
        create_writes(ROOT_PATH, DATE, rows, {}, "example ", 1002, 0)
    with pytest.raises(MaintenanceError):
        index_events([event(2), event(2)])
    writes, _ = create_writes(ROOT_PATH, None, {}, {}, "Example", 1000, 0)
    assert all(w["currentDocument"] == {"exists": False} for w in writes)


async def test_stale_data_and_wrong_vehicle(client):
    doc = cloud(client)
    service = Maintenance(client)
    snapshot = await service.read("101")
    assert snapshot["km"] == 1300 and snapshot["rules"] == 1 and "private" not in str(snapshot)
    doc["updateTime"] = "2025-01-03T00:00:00Z"
    with pytest.raises(MaintenanceError):
        await service.write(
            "101",
            dict(action="complete", revision=snapshot["revision"], km=1100, event_id=1, when=DATE),
        )
    with pytest.raises(MaintenanceError):
        await service.read("102")
    client.async_commit.assert_not_called()
    client.async_garage_data.return_value["garage_km_revision"] = [
        {"id_user_garage": 101, "km": 1200, "km_meas_at_review": 270, "unix_time_ms": 100}
    ]
    assert (await service.read("101"))["km"] == 1230
    with pytest.raises(MaintenanceError):
        await service.write(
            "101", dict(action="correct", km=1200, revision=snapshot["reading_version"])
        )
    client.async_correct_km.assert_not_called()


async def test_transport_no_retry():
    client = RideetClient(None, AUTH)
    client._api_token = AsyncMock(return_value="example")
    client._request = AsyncMock(side_effect=ApiError(403))
    with pytest.raises(ApiError):
        await client.async_correct_km("101", 1245, 1000)
    client._request.assert_awaited_once()
    assert client._request.call_args.args[0] == "PUT"
    assert client._request.call_args.kwargs["data"] == {
        "id_user_moto": 101,
        "km": 1245,
        "unix_time_ms": 1000,
    }
    with pytest.raises(MaintenanceError):
        mileage({"garage": []}, "101", 0, 1)


async def test_panel_reads_and_guarded_write(hass, mock_client, hass_ws_client):
    entry = await setup_entry(hass)
    cloud(mock_client, DATE)
    ws = await hass_ws_client(hass)
    query = {"type": "rideet/maintenance", "entry_id": entry.entry_id, "vehicle_id": "101"}
    await ws.send_json({"id": 1, **query})
    response = await ws.receive_json()
    assert response["success"], response
    data = response["result"]
    assert data["can_write"] and data["count"] == 2
    create = {
        **query,
        "type": "rideet/maintenance_write",
        "revision": data["revision"],
        "action": "create",
        "name": "Check",
        "km": 2000,
    }
    await ws.send_json({"id": 2, **create, "confirm": False})
    assert not (await ws.receive_json())["success"]
    mock_client.async_commit.assert_not_called()
    await ws.send_json({"id": 3, **create, "confirm": True})
    assert (await ws.receive_json())["success"]
    mock_client.async_commit.assert_awaited_once()
    await ws.send_json(
        {
            "id": 4,
            **query,
            "type": "rideet/maintenance_write",
            "revision": data["reading_version"],
            "action": "correct",
            "km": 1340,
            "confirm": True,
        }
    )
    assert (await ws.receive_json())["success"]
    mock_client.async_correct_km.assert_awaited_once()
    del create["km"]
    await ws.send_json({"id": 5, **create, "confirm": True, "month": "2029-12", "repeat": 24})
    assert (await ws.receive_json())["success"]
    assert mock_client.async_commit.await_count == 2


def test_calendar_series_preserves_mileage_and_rolls_over():
    rows = index_events([event(7)])
    before = copy.deepcopy(rows)
    registered = "2024-12"
    first = "2027-01"
    writes, key = create_writes(
        ROOT_PATH, DATE, rows, {}, "Filter", None, 24, month=first, registered=registered
    )
    rule, append = writes
    assert rule["currentDocument"] == {"exists": False}
    data = decode_firestore({"mapValue": {"fields": rule["update"]["fields"]}})
    assert data["is_months"] and not data["is_mileage"] and data["periodic"]
    assert data["months"] == 25 and data["repeat_months"] == 24
    assert data["kms"] is data["repeat_kms"] is None
    assert "update" not in append and append["currentDocument"] == {"updateTime": DATE}
    values = append["transform"]["fieldTransforms"][0]["appendMissingElements"]["values"]
    events = [decode_firestore(v) for v in values]
    assert [e["service_months"] for e in events[:3]] == [25, 49, 73]
    assert all(
        e["service_interval_id"] == key
        and e["service_kms"] == 0
        and not e["is_done"]
        and e["is_months"]
        and not e["is_mileage"]
        for e in events
    )
    assert rows == before
    with pytest.raises(MaintenanceError, match="already"):
        create_writes(
            ROOT_PATH,
            DATE,
            index_events(values),
            {},
            "filter",
            None,
            0,
            month="2029-01",
            registered=registered,
        )
    single, _ = create_writes(
        ROOT_PATH, None, {}, {}, "Check", None, 0, month="2024-12", registered=registered
    )
    assert len(single[1]["update"]["fields"]["events"]["arrayValue"]["values"]) == 1


@pytest.mark.parametrize(
    ("month", "km", "repeat"),
    [
        ("2026-01", 100, 24),
        ("2026-13", None, 1),
        ("2026-1", None, 1),
        ("2023-12", None, 1),
        ("2026-01", None, -1),
        ("2026-01", None, 241),
        (None, None, 1),
    ],
)
def test_invalid_calendar(month, km, repeat):
    with pytest.raises(MaintenanceError):
        create_writes(
            ROOT_PATH, DATE, {}, {}, "Check", km, repeat, month=month, registered="2024-01"
        )


async def test_calendar_requires_stable_registration(client):
    doc = cloud(client)
    service = Maintenance(client)
    get = client.async_document.side_effect
    garage = await get("garage")

    async def lookup(path, params=None):
        if path == "garage":
            assert "registration_timestamp" in params["mask.fieldPaths"]
            return garage
        return await get(path, params)

    client.async_document.side_effect = lookup
    initial = await service.read("101")
    assert initial["registration_month"] is None
    msg = dict(
        action="create", name="Check", month="2029-12", repeat=24, revision=initial["revision"]
    )
    with pytest.raises(MaintenanceError, match="registration"):
        await service.write("101", msg)
    garage["documents"][0]["fields"]["registration_timestamp"] = {
        "timestampValue": "2021-11-15T00:00:00Z"
    }
    with pytest.raises(MaintenanceError, match="changed"):
        await service.write("101", msg)
    client.async_commit.assert_not_called()
    snapshot = await service.read("101")
    assert snapshot["registration_month"] == "2021-11"
    await service.write("101", {**msg, "revision": snapshot["revision"]})
    _, append = client.async_commit.call_args.args[0]
    values = append["transform"]["fieldTransforms"][0]["appendMissingElements"]["values"]
    doc["fields"]["events"]["arrayValue"]["values"].extend(values)
    result = await service.read("101")
    assert result["groups"][0] == initial["groups"][0]
    assert [e["month"] for e in result["groups"][1]["events"][:2]] == ["2029-12", "2031-12"]
    assert result["reading_version"] == initial["reading_version"]
    client.async_correct_km.assert_not_called()
