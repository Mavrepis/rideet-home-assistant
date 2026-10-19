"""Decode Rideet data without inventing timestamps or accuracy."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class Vehicle:
    """Only the vehicle fields needed for Home Assistant."""

    id: str
    name: str
    user_id: str | None = None
    tracker_status: dict | None = None


def timestamp(value: Any) -> str | None:
    """Normalize epoch seconds/milliseconds/microseconds or aware ISO times."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or (
        isinstance(value, str) and re.fullmatch(r"\d+(?:\.\d+)?", value)
    ):
        number = float(value)
        if not math.isfinite(number):
            return None
        if number > 1e14:
            number /= 1e6
        elif number > 1e11:
            number /= 1000
        try:
            return datetime.fromtimestamp(number, UTC).isoformat()
        except OverflowError, ValueError, OSError:
            return None
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(UTC).isoformat() if parsed.tzinfo else None
        except ValueError:
            return None
    return None


def position_id(value: Any) -> int | None:
    """Validate the nonnegative incremental position cursor."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if number >= 0 else None


def normalize_position(row: Any, vehicle_id: str) -> dict[str, Any] | None:
    """Validate a GPS fix and keep only known, supported fields."""
    if not isinstance(row, dict):
        return None
    lat = row.get("lat", row.get("latitude"))
    lng = row.get("lng", row.get("longitude", row.get("lon")))
    if isinstance(lat, bool) or isinstance(lng, bool):
        return None
    try:
        lat, lng = float(lat), float(lng)
    except TypeError, ValueError, OverflowError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    result: dict[str, Any] = {
        "latitude": lat,
        "longitude": lng,
        "vehicle_id": vehicle_id,
        "position_type": "gps",
    }
    original = row.get("datetime_timestamp", row.get("unix_time_ms", row.get("timestamp")))
    if parsed := timestamp(original):
        result["location_time"] = parsed
    elif original is not None:
        result["location_time_unparsed"] = str(original)[:100]
    if (identifier := position_id(row.get("id_moto_position"))) is not None:
        result["position_id"] = identifier
    accuracy = row.get("gps_accuracy")
    if (
        isinstance(accuracy, (int, float))
        and not isinstance(accuracy, bool)
        and math.isfinite(accuracy)
        and accuracy >= 0
    ):
        result["gps_accuracy"] = accuracy
    return result


def newer_position(candidate: dict, previous: dict) -> dict:
    """Prefer fix time, then cursor; never replace known time with an older fix."""
    if candidate.get("location_time") and previous.get("location_time"):
        return max(
            (candidate, previous),
            key=lambda p: (p["location_time"], p.get("position_id", -1)),
        )
    if "position_id" in candidate and "position_id" in previous:
        return candidate if candidate["position_id"] >= previous["position_id"] else previous
    if candidate.get("location_time"):
        return candidate
    if previous.get("location_time"):
        return previous
    return candidate


def update_position(rows: list, vehicle_id: str, cached: dict) -> dict:
    """Advance the cursor even for invalid records and preserve the last fix."""
    cursor = position_id(cached.get("cursor")) or 0
    previous = cached.get("position")
    latest = dict(previous) if isinstance(previous, dict) else None
    for row in rows:
        if not isinstance(row, dict):
            continue
        if (identifier := position_id(row.get("id_moto_position"))) is not None:
            cursor = max(cursor, identifier)
        if (candidate := normalize_position(row, vehicle_id)) is not None:
            latest = newer_position(candidate, latest) if latest else candidate
    if latest:
        latest = {**latest, "cloud_checked_at": datetime.now(UTC).isoformat()}
    return {"cursor": cursor, "position": latest}


def decode_firestore(value: dict) -> Any:
    """Decode the Firestore REST typed value representation."""
    if "mapValue" in value:
        return {k: decode_firestore(v) for k, v in value["mapValue"].get("fields", {}).items()}
    if "arrayValue" in value:
        return [decode_firestore(v) for v in value["arrayValue"].get("values", [])]
    if "integerValue" in value:
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "nullValue" in value:
        return None
    for kind in (
        "stringValue",
        "booleanValue",
        "timestampValue",
        "referenceValue",
        "bytesValue",
        "geoPointValue",
    ):
        if kind in value:
            return value[kind]
    raise ValueError("Unsupported Firestore field")
