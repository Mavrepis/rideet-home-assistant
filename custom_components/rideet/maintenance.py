"""Read manual services on demand and apply explicit, version-checked edits."""

import asyncio
import hashlib
import json
import re
import secrets
import time
from datetime import UTC, datetime
from urllib.parse import quote

from homeassistant.util import dt as dt_util

from .api import ApiError, RideetClient, RideetError
from .models import decode_firestore

EVENTS = "manual-maintenance-events/manual-maintenance-events"
RULES = "manual-maintenance-intervals"
ROOT = "projects/rideetapp/databases/(default)/documents/users/"
CONFLICT = "Rideet has changed. Refresh and review the current data before trying again."


class MaintenanceError(Exception):
    """Only raise with fixed user-facing messages."""


def require(ok, message="Unexpected Rideet record format. No change was submitted."):
    if not ok:
        raise MaintenanceError(message)


def number(value):
    return type(value) is int and value >= 0


def fingerprint(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def fields(doc):
    return {key: decode_firestore(value) for key, value in doc["fields"].items()}


def encode(value):
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, datetime):
        return {"timestampValue": value.isoformat()}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, dict):
        return {"mapValue": {"fields": {k: encode(v) for k, v in value.items()}}}
    raise ValueError("Invalid service value")


def index_events(raw):
    """Keep the original typed values for all writes, including unknown fields."""
    require(isinstance(raw, list))
    index = {}
    for i, item in enumerate(raw):
        row = fields(item["mapValue"])
        key = row["id_maintenance_event"]
        require(number(key) and key not in index and type(row["is_done"]) is bool)
        require(isinstance(row["service_interval_id"], str) and row["service_interval_id"])
        index[key] = (i, row)
    return index


def month_index(value):
    """Return a zero-based month within a year, offset by whole years."""
    require(
        isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", value),
        "Enter a month in YYYY-MM format.",
    )
    return int(value[:4]) * 12 + int(value[5:]) - 1


def month_label(index):
    year, month = divmod(index, 12)
    return f"{year:04d}-{month + 1:02d}"


def registration_month(doc):
    """Rideet stores month targets as the vehicle's age at each service."""
    stamp = doc["fields"].get("registration_timestamp", {}).get("timestampValue")
    if not isinstance(stamp, str):
        return None
    try:
        registered = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if not registered.tzinfo or registered.year < 1900 or registered > dt_util.now():
        return None
    return dt_util.as_local(registered).strftime("%Y-%m")


def calendar_target(row, registered):
    offset = row.get("service_months")
    if registered and number(offset) and month_index(registered) + offset < 120000:
        return month_label(month_index(registered) + offset)
    return None


def creatable(name, km, repeat, rows, month, registered):
    require(
        isinstance(name, str) and 0 < len(name.strip()) <= 80 and name.isprintable(),
        "Enter a task name of up to 80 characters.",
    )
    require(number(repeat), "Enter a valid interval.")
    if month is not None:
        require(km is None, "Choose either a month or a mileage target.")
        require(registered, "Check the vehicle registration date in Rideet.")
        origin = month_index(registered)
        first = month_index(month) - origin
        horizon = month_index(dt_util.now().strftime("%Y-%m")) - origin + 240
        require(first >= 0, "Choose a month on or after registration.")
        require(repeat <= 240, "Choose an interval of up to 240 months.")
        field = "service_months"
    else:
        require(number(km) and 0 < km <= 9999999 and repeat <= 9999999, "Enter a valid distance.")
        first, horizon, field = km, 500000, "service_kms"
    name = name.strip()
    # Include the first occurrence at or beyond the app's generation horizon.
    count = 1 + max(0, (horizon - first + repeat - 1) // repeat) if repeat else 1
    require(
        count <= 2000, "Too many future occurrences. Choose a longer interval or a one-time task."
    )
    targets = range(first, first + count * (repeat or 1), repeat or 1)
    for _, row in rows.values():
        if row["description"].strip().casefold() == name.casefold() and (
            month is None or row.get("is_months")
        ):
            require(
                row.get(field) not in targets,
                "This task already has an occurrence at that target.",
            )
    return name, targets


def create_writes(root, version, rows, rules, name, km, repeat, *, month=None, registered=None):
    name, targets = creatable(name, km, repeat, rows, month, registered)
    calendar = month is not None
    interval = str(1000000000 + secrets.randbelow(9000000000))
    require(
        interval not in rules
        and all(r["service_interval_id"] != interval for _, r in rows.values()),
        CONFLICT,
    )
    shared = dict(
        service_interval_id=interval,
        description=name,
        is_mileage=not calendar,
        is_hours=False,
        is_months=calendar,
    )
    now = datetime.now(UTC)
    rule = dict(
        **shared,
        periodic=bool(repeat),
        kms=km,
        miles=None,
        months=targets[0] if calendar else None,
        hours=None,
        repeat_miles=None,
        repeat_kms=repeat if repeat and not calendar else None,
        repeat_hours=None,
        repeat_months=repeat if repeat and calendar else None,
        created_timestamp=now,
        updated_timestamp=now,
    )
    events = [
        encode(
            dict(
                **shared,
                id_maintenance_event=i,
                service_kms=0 if calendar else target,
                service_miles=0,
                service_hours=0,
                service_months=target if calendar else 0,
                is_done=False,
                done_kms=None,
                done_miles=None,
                done_hours=None,
                done_timestamp=None,
                notes=None,
            )
        )
        for i, target in enumerate(targets, max(rows, default=0) + 1)
    ]
    # No read-modify-replace for creation. Firestore appends to the existing array.
    writes = [
        {
            "update": {
                "name": root + RULES + "/" + interval,
                "fields": encode(rule)["mapValue"]["fields"],
            },
            "currentDocument": {"exists": False},
        }
    ]
    if version:
        writes.append(
            {
                "transform": {
                    "document": root + EVENTS,
                    "fieldTransforms": [
                        {"fieldPath": "events", "appendMissingElements": {"values": events}}
                    ],
                },
                "currentDocument": {"updateTime": version},
            }
        )
    else:
        writes.append(
            {
                "update": {
                    "name": root + EVENTS,
                    "fields": {"events": {"arrayValue": {"values": events}}},
                },
                "currentDocument": {"exists": False},
            }
        )
    return writes, interval


def completion_write(root, version, raw, rows, event_id, km, when):
    require(number(event_id) and event_id in rows and version, CONFLICT)
    require(number(km) and km <= 9999999, "Enter an actual odometer reading.")
    require(isinstance(when, str) and len(when) <= 40, "Enter a valid service date.")
    try:
        done = datetime.fromisoformat(when)
    except ValueError:
        raise MaintenanceError("Enter a valid service date.") from None
    require(
        done.tzinfo and datetime(1900, 1, 1, tzinfo=UTC) <= done <= datetime.now(UTC),
        "Choose a service date up to today.",
    )
    i, row = rows[event_id]
    require(
        row["is_done"] is False
        and row.get("is_skipped") in (False, None)
        and all(
            row.get(k) is None for k in ("done_timestamp", "done_kms", "done_miles", "done_hours")
        ),
        "This occurrence has existing completion data. Review it in Rideet.",
    )
    # Firestore has no array-index mask. Copy only this one map, keeping every typed sibling intact.
    values = raw.copy()
    prev = raw[i]["mapValue"]["fields"]
    values[i] = {
        "mapValue": {
            "fields": {
                **prev,
                "is_done": encode(True),
                "done_kms": encode(km),
                "done_timestamp": encode(done.astimezone(UTC)),
            }
        }
    }
    return {
        "update": {"name": root + EVENTS, "fields": {"events": {"arrayValue": {"values": values}}}},
        "updateMask": {"fieldPaths": ["events"]},
        "currentDocument": {"updateTime": version},
    }


def mileage(data, vehicle_id, initial, metres):
    """Mirror the app's correction baseline. Missing measurements are unknown."""
    require(number(metres))
    garage = [v for v in data["garage"] if str(v.get("id_user_garage")) == vehicle_id]
    require(len(garage) == 1 and garage[0].get("id_rideet_box") not in (0, None, "", "0"))
    revisions = data["garage_km_revision"]
    require(isinstance(revisions, list))
    history = [v for v in revisions if str(v["id_user_garage"]) == vehicle_id]
    distance = metres // 1000
    if history:
        require(all(number(v["unix_time_ms"]) for v in history))
        latest = max(history, key=lambda v: v["unix_time_ms"])
        require(sum(v["unix_time_ms"] == latest["unix_time_ms"] for v in history) == 1)
        initial = latest["km"]
        baseline = latest["km_meas_at_review"]
        require(number(baseline) and baseline <= distance)
        distance -= baseline
    require(number(initial))
    return initial + distance, fingerprint(vehicle_id, initial, metres, history)


class Maintenance:
    """One account lock serializes panel requests. No mutations on poll or startup."""

    def __init__(self, client: RideetClient):
        self.client = client
        self.lock = asyncio.Lock()

    async def documents(self, path, mask=None):
        params = {"pageSize": 100}
        if mask:
            params["mask.fieldPaths"] = mask
        docs = []
        for _ in range(25):
            result = await self.client.async_document(path, params)
            docs.extend(result.get("documents", []))
            if not (token := result.get("nextPageToken")):
                return docs
            params["pageToken"] = token
        raise MaintenanceError("Rideet returned an incomplete collection.")

    async def garage(self, vehicle_id):
        docs = await self.documents(
            "garage", ["id_user_garage", "total_km", "registration_timestamp"]
        )
        hits = [d for d in docs if str(fields(d).get("id_user_garage")) == vehicle_id]
        require(len(hits) == 1, "Could not uniquely match this vehicle to the Rideet garage.")
        doc = hits[0]
        key = doc["name"].rsplit("/", 1)[1]
        require(
            key
            and key not in {".", ".."}
            and doc["name"] == ROOT + self.client.uid + "/garage/" + key
        )
        return "garage/" + quote(key, safe="") + "/", doc

    async def tasks(self, path, doc):
        try:
            event_doc = await self.client.async_document(path + EVENTS)
        except ApiError as err:
            if err.status != 404:
                raise
            raw, version = [], None
        else:
            require(event_doc["name"] == doc["name"] + "/" + EVENTS)
            version = event_doc["updateTime"]
            require(version)
            raw = event_doc["fields"]["events"]["arrayValue"].get("values", [])
        rows = index_events(raw)
        rules = {}
        versions = {}
        for d in await self.documents(path + RULES):
            rule = fields(d)
            key = rule["service_interval_id"]
            require(
                isinstance(key, str)
                and key
                and key not in rules
                and d["name"] == doc["name"] + "/" + RULES + "/" + key
            )
            versions[key] = d["updateTime"]
            rules[key] = rule
        require(
            version or not rules, "Schedules exist but the event list is missing. Check Rideet."
        )
        return (
            raw,
            rows,
            rules,
            version,
            fingerprint(doc["name"], registration_month(doc), version, versions),
        )

    async def reading(self, path, doc, vehicle_id):
        dashboard = await self.client.async_document(
            path + "dashboard/dashboard", {"mask.fieldPaths": "tot_distance_m"}
        )
        data = await self.client.async_garage_data()
        return mileage(
            data, vehicle_id, fields(doc).get("total_km"), fields(dashboard)["tot_distance_m"]
        )

    async def read(self, vehicle_id):
        path, doc = await self.garage(vehicle_id)
        _, rows, rules, _, revision = await self.tasks(path, doc)
        try:
            km, reading_version = await self.reading(path, doc, vehicle_id)
        except RideetError, MaintenanceError, KeyError, ValueError, TypeError:
            km = reading_version = None
        registered = registration_month(doc)
        groups = {}
        for key, (_, row) in rows.items():
            rule_id = row["service_interval_id"]
            rule = rules.get(rule_id, {})
            group = groups.setdefault(
                rule_id,
                {
                    "name": row["description"].strip(),
                    "repeat": rule.get("repeat_kms"),
                    "events": [],
                },
            )
            group["events"].append(
                {
                    "id": key,
                    "target": row.get("service_kms") if row.get("is_mileage") else None,
                    "done": row["is_done"],
                    "at": row.get("done_timestamp"),
                    "km": row.get("done_kms"),
                    "skipped": bool(row.get("is_skipped")),
                }
            )
            if row.get("is_months") and not row.get("is_mileage"):
                group["repeat_months"] = rule.get("repeat_months")
                group["events"][-1]["month"] = calendar_target(row, registered)
        return {
            "registration_month": registered,
            "current_month": dt_util.now().strftime("%Y-%m"),
            "revision": revision,
            "reading_version": reading_version,
            "km": km,
            "groups": list(groups.values()),
            "count": len(rows),
            "rules": len(rules),
        }

    async def write(self, vehicle_id, msg):
        path, doc = await self.garage(vehicle_id)
        action = msg["action"]
        km = msg.get("km")
        require(action == "create" or "month" not in msg, "Unexpected month target.")
        if action == "correct":
            current, version = await self.reading(path, doc, vehicle_id)
            require(version == msg["revision"], CONFLICT)
            require(
                number(km) and 0 < km <= 9999999 and current != km,
                "Enter a different positive reading.",
            )
            await self.client.async_correct_km(vehicle_id, km, int(time.time() * 1000))
            return
        raw, rows, rules, version, revision = await self.tasks(path, doc)
        require(revision == msg["revision"], CONFLICT)
        root = doc["name"] + "/"
        if action == "create":
            writes, _ = create_writes(
                root,
                version,
                rows,
                rules,
                msg.get("name"),
                km,
                msg.get("repeat", 0),
                month=msg.get("month"),
                registered=registration_month(doc),
            )
        elif action == "complete":
            writes = [
                completion_write(root, version, raw, rows, msg.get("event_id"), km, msg.get("when"))
            ]
        else:
            raise MaintenanceError("Unknown action.")
        await self.client.async_commit(writes)
