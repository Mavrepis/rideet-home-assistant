"""Verify trip membership, record attribution and scoped browsing."""

from unittest.mock import Mock

import pytest

from custom_components.rideet.models import Vehicle
from custom_components.rideet.panel import websocket_trips
from custom_components.rideet.performance import trip_page, trip_summary

from .test_integration import entity_id, make_entry
from .test_performance import SESSION, TRIP


def snapshot():
    return {
        "trips": [
            {
                **TRIP,
                "id_trip": 10,
                "start_unix_time_ms": 1792242800000,
                "stop_unix_time_ms": 1792242810000,
                "duration_s": 0,
            },
            {**TRIP, "id_user_moto": "101", "distance_m": 12000, "duration_s": 1800},
            {**TRIP, "id_trip": 11, "id_user_garage": 202},
        ],
        "sessions": [
            {
                **SESSION,
                "id_user_moto": 101,
                "file_url": "private",
                "start_unix_time_ms": 1792342800000,
            },
            {
                **SESSION,
                "id_session": 2,
                "top_speed": 105,
                "max_pos_lean_angle": 46,
                "max_deceleration": -1.1,
            },
            {**SESSION, "id_session": 3, "id_trip": 10, "top_speed": 132},
            {**SESSION, "id_session": 4, "top_speed": 199, "exclude_from_max_values": 1},
            {**SESSION, "id_session": 5, "id_user_garage": 202, "top_speed": 245},
        ],
        "tripsSessionsLinks": [
            {"id_session": 1, "id_trip": "9"},
            {"id_session": "1", "id_trip": 9},
            {"id_session": 2, "id_trip": 9},
            {"id_session": 4, "id_trip": 9},
            {"id_session": 5, "id_trip": 9},
            None,
            {},
        ],
    }


def test_multi_session_trip_records_and_average():
    summary = trip_summary(snapshot(), "101")
    latest, previous = summary["rides"]
    assert latest["session_count"] == 3
    assert latest["eligible_count"] == 2
    assert latest["top_speed_kmh"] == 120
    assert latest["max_lean_degrees"] == latest["positive_lean"] == 46
    assert latest["negative_lean"] == 42
    assert latest["max_braking_g"] == 1.1
    assert latest["average_speed_kmh"] == 24
    assert previous["average_speed_kmh"] is None
    assert summary["linked_session_count"] == 4
    assert summary["records"]["top_speed_kmh"]["id"] == "10"
    assert summary["records"]["max_lean_degrees"]["id"] == "9"
    assert summary["records"]["max_lean_degrees"]["end"] == latest["end"]
    assert summary["records"]["max_acceleration_g"]["id"] == "9"
    assert summary["details"]["9"][-1]["eligible"] is False
    assert "private" not in str(summary)


def test_no_guessed_links_or_false_record_winners():
    data = snapshot()
    data["tripsSessionsLinks"] = [
        {"id_session": 3, "id_trip": 9},
        {"id_session": 2, "id_trip": 9, "id_user_moto": 202},
    ]
    result = trip_summary(data, "101")
    assert result["linked_session_count"] == 0
    assert result["top_speed_kmh"] == 132
    assert result["records"] == {}
    assert all(r["top_speed_kmh"] is None for r in result["rides"])
    data["tripsSessionsLinks"] = None
    assert trip_summary(data, "101")["linked_session_count"] == 1


def test_paging_past_100_and_session_paging():
    data = {
        "trips": [
            {**TRIP, "id_trip": i, "start_unix_time_ms": 1792300000000 + i * 1000}
            for i in range(323)
        ],
        "sessions": [{**SESSION, "id_session": i, "id_trip": 1} for i in range(29)],
    }
    result = trip_summary(data, "101")
    page = trip_page(result, 0, 12, "1", 25)
    assert page["offset"] == 312 and len(page["rides"]) == 11 and page["total"] == 323
    assert page["selected"] == "1" and len(page["sessions"]) == 4
    assert len(trip_page(result, 0, 12, "1")["sessions"]) == 25
    assert trip_page(result, 9999, 12)["offset"] == 312
    assert trip_page({}, 0, 12)["rides"] == []
    with pytest.raises(ValueError):
        trip_page(result, 0, 12, "unknown")


async def test_latest_entities_and_trip_websocket(hass, mock_client, hass_ws_client):
    mock_client.async_vehicles.return_value = [Vehicle("101", "Test bike", "77")]
    mock_client.async_trips.return_value = snapshot()
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for key, value in {
        "distance_km": 12,
        "duration_s": 1800,
        "average_speed_kmh": 24,
        "top_speed_kmh": 120,
        "max_lean_degrees": 46,
        "max_acceleration_g": 0.65,
        "max_braking_g": 1.1,
    }.items():
        sensor = hass.states.get(entity_id(hass, "sensor", suffix=f"latest_{key}"))
        assert float(sensor.state) == pytest.approx(value)
        assert sensor.attributes["trip_start"]
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "rideet/vehicles"})
    result = await ws.receive_json()
    overview = result["result"]["vehicles"][0]["telemetry"]["trips"]
    assert "rides" not in overview and "details" not in overview
    assert overview["linked_session_count"] == 4
    msg = {
        "id": 2,
        "type": "rideet/trips",
        "entry_id": entry.entry_id,
        "vehicle_id": "101",
        "trip_id": "9",
    }
    cache = entry.runtime_data.cache["101"]
    selected = entry.runtime_data.telemetry["101"]["trips"]
    cache["history"] = [
        {"location_time": selected["rides"][0]["start"], "latitude": 38, "longitude": 24}
    ]
    await ws.send_json(msg)
    response = await ws.receive_json()
    assert response["result"]["rides"][0]["gps_count"] == 1
    assert response["result"]["rides"][1]["gps_count"] == 0
    assert all(s["gps_count"] == 0 for s in response["result"]["sessions"])
    assert "gps_count" not in selected["rides"][0]
    assert "latitude" not in str(response)
    assert response["success"]
    assert len(response["result"]["sessions"]) == 3
    assert "private" not in str(response)
    await ws.send_json({**msg, "id": 3, "trip_id": "11"})
    assert (await ws.receive_json())["error"]["code"] == "not_found"
    await ws.send_json({**msg, "id": 4, "limit": 51})
    assert not (await ws.receive_json())["success"]
    connection = Mock()
    connection.user.permissions.check_entity.return_value = False
    websocket_trips(hass, connection, msg)
    connection.send_error.assert_called_with(
        2, "unauthorized", "No permission to read this vehicle"
    )
    mock_client.async_trips.assert_awaited_once()
    mock_client.async_trips.return_value = {"sessions": [SESSION], "trips": [TRIP]}
    entry.runtime_data._next_telemetry = 0
    await entry.runtime_data.async_refresh()
    assert (
        hass.states.get(entity_id(hass, "sensor", suffix="latest_top_speed_kmh")).state == "unknown"
    )


def test_cloud_time_aliases_and_linked_bounds():
    data = {
        "trips": [{"id_trip": 9, "id_user_moto": 101, "duration_s": 30}],
        "sessions": [
            {
                **SESSION,
                "id_trip": 9,
                "unix_time_ms_start": 1792342800000,
                "unix_time_ms_end": 1792342830000,
                "start_latitude": 38,
            },
            {
                **SESSION,
                "id_session": 2,
                "id_trip": 9,
                "startTimeMs": 1792343200000,
                "stopTimeMs": 1792343260000,
            },
        ],
    }
    result = trip_summary(data, "101")
    trip = result["rides"][0]
    assert trip["start"] == result["details"]["9"][0]["start"]
    assert trip["end"] == result["details"]["9"][1]["end"]
    assert trip["start"] < trip["end"]
    assert result["details"]["9"][1]["duration_s"] == 60
    assert "start_latitude" not in str(result)
    assert result["timing_diagnostics"]["dated_sessions"] == 2
    data["sessions"][0]["unix_time_ms_start"] = 0
    assert trip_summary(data, "101")["rides"][0]["start"] is None
