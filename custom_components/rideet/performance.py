"""Interpret the app's cloud summaries; never infer telemetry from GPS fixes."""

from __future__ import annotations

import math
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


def trip_summary(data: dict, vehicle_id: str) -> dict:
    """Use each session once, respecting Rideet's exclude-from-max-values flag."""
    sessions = {
        str(row["id_session"]): row
        for row in data.get("sessions", [])
        if isinstance(row, dict)
        and _matches_vehicle(row, vehicle_id)
        and row.get("id_session") is not None
    }
    eligible = [
        row for row in sessions.values() if row.get("exclude_from_max_values") in (0, "0", False)
    ]
    trips = {
        str(row["id_trip"]): row
        for row in data.get("trips", [])
        if isinstance(row, dict)
        and _matches_vehicle(row, vehicle_id)
        and row.get("id_trip") is not None
    }
    recent = []
    for identifier, row in trips.items():
        title = row.get("title")
        recent.append(
            {
                "id": identifier,
                "title": title[:120] if isinstance(title, str) else "Ride",
                "start": timestamp(row.get("start_unix_time_ms")),
                "end": timestamp(row.get("stop_unix_time_ms")),
                "distance_km": value / 1000
                if (value := _positive(row.get("distance_m"))) is not None
                else None,
                "duration_s": _positive(row.get("duration_s")),
            }
        )
    recent.sort(key=lambda row: row["start"] or "", reverse=True)
    return {
        "trip_count": len(trips),
        "session_count": len(sessions),
        "performance_session_count": len(eligible),
        "excluded_session_count": sum(
            row.get("exclude_from_max_values") in (1, "1", True) for row in sessions.values()
        ),
        "performance_fields": [
            key for key in _PERFORMANCE_FIELDS if any(key in row for row in eligible)
        ],
        "top_speed_kmh": _maximum(eligible, "top_speed"),
        "max_lean_degrees": _maximum(
            eligible, "max_pos_lean_angle", "max_neg_lean_angle", absolute=True
        ),
        "max_acceleration_g": _maximum(eligible, "max_acceleration"),
        "max_braking_g": _maximum(eligible, "max_deceleration", absolute=True),
        "recent_trips": recent[:100],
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
