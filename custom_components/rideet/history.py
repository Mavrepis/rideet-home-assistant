"""Bounded history of reported GPS fixes, independent of Recorder sampling."""

from bisect import bisect_left, bisect_right
from datetime import UTC, datetime, timedelta
from operator import itemgetter

from .const import MAX_HISTORY_POINTS
from .models import normalize_position, timestamp


def merge_history(
    previous: list, rows: list, vehicle_id: str, days: int, *, now: datetime | None = None
) -> list[dict]:
    """Keep all dated fixes returned by Rideet, deduplicate, sort, and prune."""
    now = now or datetime.now(UTC)
    cutoff = (now - timedelta(days=days)).isoformat()
    latest = (now + timedelta(minutes=5)).isoformat()
    points: dict[tuple, dict] = {}
    for row in [*previous, *rows]:
        if not isinstance(row, dict):
            continue
        # Archived fixes use the same normalized fields as the tracker.
        raw = dict(row)
        if "location_time" in row:
            raw["datetime_timestamp"] = row["location_time"]
        if "position_id" in row:
            raw["id_moto_position"] = row["position_id"]
        point = normalize_position(raw, vehicle_id)
        if not point or not (when := point.get("location_time")) or not cutoff <= when <= latest:
            continue
        key = (
            ("id", point["position_id"])
            if "position_id" in point
            else ("fix", when, point["latitude"], point["longitude"])
        )
        points[key] = point
    return sorted(points.values(), key=lambda p: (p["location_time"], p.get("position_id", -1)))[
        -MAX_HISTORY_POINTS:
    ]


def _bounds(points: list[dict], start: str, end: str) -> tuple[int, int]:
    """Inclusive UTC interval in the time-sorted archive returned by merge_history."""
    when = itemgetter("location_time")
    return bisect_left(points, start, key=when), bisect_right(points, end, key=when)


def gps_count(points: list[dict], row: dict) -> int:
    """Trips and sessions already have normalized UTC timestamps."""
    start, end = row.get("start"), row.get("end")
    if not start or not end or start >= end:
        return 0
    left, right = _bounds(points, start, end)
    return right - left


def history_window(points: list[dict], start: str, end: str, limit: int) -> dict:
    """Return a bounded display sample; retain the full local archive separately."""
    start, end = timestamp(start), timestamp(end)
    if not start or not end or start > end:
        raise ValueError("Invalid history interval")
    left, right = _bounds(points, start, end)
    filtered = points[left:right]
    count = len(filtered)
    if count > limit:
        filtered = [filtered[round(i * (count - 1) / (limit - 1))] for i in range(limit)]
    return {
        "points": [[p["latitude"], p["longitude"], p["location_time"]] for p in filtered],
        "total": count,
        "sampled": count > limit,
    }
