"""Interpret the app's cloud summaries; never infer telemetry from GPS fixes."""

from __future__ import annotations

import math
import re
from datetime import datetime
from functools import lru_cache
from typing import Any

from .models import timestamp


def number(value: Any) -> float | None:
    """Accept finite JSON numbers/numeric strings, including a real zero."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except ValueError, TypeError, OverflowError:
        return None
    return value if math.isfinite(value) else None


def _positive(value: Any) -> float | None:
    result = number(value)
    return result if result is not None and result >= 0 else None


def _maximum(rows: list[dict], *keys: str, absolute: bool = False) -> float | None:
    values = [number(row.get(key)) for row in rows for key in keys]
    values = [abs(value) if absolute else value for value in values if value is not None]
    values = [value for value in values if value >= 0]
    return max(values) if values else None


def _matches_vehicle(row: dict, vehicle_id: str) -> bool:
    """Require a vehicle ID and agreement between all supplied aliases."""
    identifiers = [
        str(row[key]) for key in ("id_user_moto", "id_user_garage") if row.get(key) is not None
    ]
    return bool(identifiers) and all(identifier == vehicle_id for identifier in identifiers)


_PERFORMANCE_FIELDS = (
    "top_speed",
    "max_pos_lean_angle",
    "max_neg_lean_angle",
    "max_acceleration",
    "max_deceleration",
)


def _identifier(value: Any) -> str | None:
    """Normalize integer/string keys without treating booleans as IDs."""
    if type(value) not in (int, str):
        return None
    key = str(value).strip()
    return key if 0 < len(key) <= 128 else None


def _linked_sessions(data, vehicle_id, trips, sessions):
    """Use explicit membership only. A session with conflicting parents stays unassigned."""
    parents: dict[str, set[str]] = {}
    links = data.get("tripsSessionsLinks")
    if not isinstance(links, list):
        links = []
    for row in links:
        if not isinstance(row, dict):
            continue
        if any(
            row.get(k) is not None for k in ("id_user_moto", "id_user_garage")
        ) and not _matches_vehicle(row, vehicle_id):
            continue
        sid = _identifier(row.get("id_session"))
        tid = _identifier(row.get("id_trip"))
        if sid in sessions and tid is not None:
            parents.setdefault(sid, set()).add(tid)

    groups = {tid: [] for tid in trips}
    for sid, row in sessions.items():
        candidates = parents.get(sid, set())
        if (direct := _identifier(row.get("id_trip"))) is not None:
            candidates.add(direct)
        if len(candidates) == 1 and (parent := next(iter(candidates))) in groups:
            groups[parent].append(row)
    return groups


def _eligible(row: dict) -> bool:
    return row.get("exclude_from_max_values") in (0, "0", False)


def _maxima(rows: list[dict]) -> dict:
    return {
        "top_speed_kmh": _maximum(rows, "top_speed"),
        "max_lean_degrees": _maximum(
            rows, "max_pos_lean_angle", "max_neg_lean_angle", absolute=True
        ),
        "positive_lean": _maximum(rows, "max_pos_lean_angle", absolute=True),
        "negative_lean": _maximum(rows, "max_neg_lean_angle", absolute=True),
        "max_acceleration_g": _maximum(rows, "max_acceleration"),
        "max_braking_g": _maximum(rows, "max_deceleration", absolute=True),
    }


# The cloud and local app use different word orders for timing columns.
# Accept only timestamp components, never e.g. start_latitude or stop_speed.
_TIME_WORDS = frozenset(
    "trip session start started begin beginning first from stop stopped end ended finish last to "
    "at time date datetime timestamp unix epoch utc ts ms s us milliseconds seconds".split()
)
_START = {"start", "started", "begin", "beginning", "first", "from"}
_END = {"stop", "stopped", "end", "ended", "finish", "last", "to"}


@lru_cache(maxsize=256)
def _time_edge(key: str) -> str | None:
    words = set(re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower().split("_"))
    if not words <= _TIME_WORDS:
        return None
    if words & _START and not words & _END:
        return "start"
    if words & _END and not words & _START:
        return "end"
    return None


def _timing(row: dict, columns: set[str]) -> dict:
    meters = _positive(row.get("distance_m"))
    duration = _positive(row.get("duration_s"))
    edges = {"start": set(), "end": set()}
    for key, raw in row.items():
        edge = _time_edge(key)
        if not edge:
            # Only report timing-like schema labels, never their payloads.
            if re.fullmatch(r"[a-zA-Z_]{1,48}", key) and re.search(
                "time|date|duration|unix|epoch|_ms$|^ts_", key, re.I
            ):
                columns.add(key)
            continue
        columns.add(key)
        value = timestamp(raw)
        if value and "2000" <= value < "2100":
            edges[edge].add(value)
    start, end = [next(iter(options)) if len(options) == 1 else None for options in edges.values()]
    if end and start and end < start:
        end = None
    if duration is None and (ms := _positive(row.get("duration_ms"))) is not None:
        duration = ms / 1000
    if duration is None and start and end:
        duration = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    return {
        "start": start,
        "end": end,
        "distance_km": meters / 1000 if meters is not None else None,
        "duration_s": duration,
        "average_speed_kmh": number(meters / duration * 3.6)
        if duration and meters is not None
        else None,
    }


RECORD_KEYS = ("top_speed_kmh", "max_lean_degrees", "max_acceleration_g", "max_braking_g")


def trip_summary(data: dict, vehicle_id: str) -> dict:
    """Reduce one account snapshot. Only retain fields used by the panel and sensors."""

    def rows(collection, key):
        return {
            identifier: row
            for row in data.get(collection, [])
            if isinstance(row, dict)
            and _matches_vehicle(row, vehicle_id)
            and (identifier := _identifier(row.get(key))) is not None
        }

    sessions = rows("sessions", "id_session")
    trips = rows("trips", "id_trip")
    groups = _linked_sessions(data, vehicle_id, trips, sessions)
    eligible = [row for row in sessions.values() if _eligible(row)]
    maxima = _maxima(eligible)
    rides = []
    details = {}
    trip_columns, session_columns = set(), set()
    for identifier, row in trips.items():
        members = groups[identifier]
        included = [session for session in members if _eligible(session)]
        details[identifier] = sorted(
            [
                {
                    **_timing(session, session_columns),
                    **_maxima([session]),
                    "eligible": _eligible(session),
                }
                for session in members
            ],
            key=lambda session: (session["start"] is None, session["start"] or ""),
        )
        timing = _timing(row, trip_columns)
        # When only session times exist, use full, explicitly linked bounds.
        # Riding duration cannot determine the end of a trip containing stops.
        parts = details[identifier]
        if parts and all(part["start"] for part in parts) and not timing["start"]:
            timing["start"] = parts[0]["start"]
        if parts and all(part["end"] for part in parts) and not timing["end"]:
            timing["end"] = max(part["end"] for part in parts)
        title = row.get("title")
        rides.append(
            {
                "id": identifier,
                "title": title.strip()[:120]
                if isinstance(title, str) and title.strip()
                else "Ride",
                **timing,
                **_maxima(included),
                "session_count": len(members),
                "eligible_count": len(included),
            }
        )
    rides.sort(key=lambda ride: (ride["start"] or "", ride["id"]), reverse=True)
    records = {}
    for key in RECORD_KEYS:
        if maxima[key] is not None:
            winner = next((ride for ride in rides if ride[key] == maxima[key]), None)
            if winner:
                records[key] = {"id": winner["id"], "start": winner["start"], "end": winner["end"]}

    return {
        "timing_diagnostics": {
            "trip_fields": sorted(trip_columns),
            "session_fields": sorted(session_columns),
            "dated_trips": sum(ride["start"] is not None for ride in rides),
            "trip_windows": sum(
                bool(ride["start"] and ride["end"] and ride["end"] > ride["start"])
                for ride in rides
            ),
            "dated_sessions": sum(
                part["start"] is not None for parts in details.values() for part in parts
            ),
        },
        "trip_count": len(trips),
        "session_count": len(sessions),
        "linked_session_count": sum(map(len, groups.values())),
        "performance_session_count": len(eligible),
        "excluded_session_count": sum(
            row.get("exclude_from_max_values") in (1, "1", True) for row in sessions.values()
        ),
        "performance_fields": [
            key for key in _PERFORMANCE_FIELDS if any(key in row for row in eligible)
        ],
        **maxima,
        "records": records,
        "rides": rides,
        "details": details,
    }


def trip_page(
    summary: dict, offset: int, limit: int, trip_id: str | None = None, session_offset: int = 0
) -> dict:
    """Return one bounded page and the selected ride's session page from memory."""
    rides = summary.get("rides", [])
    if trip_id is not None:
        index = next((i for i, row in enumerate(rides) if row["id"] == trip_id), None)
        if index is None:
            raise ValueError("Trip unavailable")
        offset = index // limit * limit
    else:
        offset = min(offset // limit, max(len(rides) - 1, 0) // limit) * limit
    page = rides[offset : offset + limit]
    if page and trip_id is None:
        trip_id = page[0]["id"]
    details = summary.get("details", {}).get(trip_id, [])
    session_offset = min(session_offset // 25, max(len(details) - 1, 0) // 25) * 25
    return {
        "offset": offset,
        "total": len(rides),
        "rides": page,
        "selected": trip_id,
        "sessions": details[session_offset : session_offset + 25],
        "session_offset": session_offset,
    }


def battery_summary(rows: list, vehicle_id: str) -> dict | None:
    """Select the newest dated voltage belonging to this vehicle (mV → V)."""
    readings = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not _matches_vehicle(row, vehicle_id):
            continue
        value = _positive(row.get("voltage_mv"))
        measured = timestamp(row.get("unix_time_ms"))
        if value is not None and measured:
            readings.append({"voltage": value / 1000, "measured_at": measured})
    return max(readings, key=lambda row: row["measured_at"]) if readings else None
