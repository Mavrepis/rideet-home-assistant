"""Retain reported fixes, enforce retention, and preserve history on upgrade."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.rideet.history import gps_count, history_window, merge_history

NOW = datetime(2026, 10, 19, 6, tzinfo=UTC)


def fix(identifier=1, age=1, lat=38):
    return {
        "id_moto_position": identifier,
        "lat": lat,
        "lng": 24,
        "datetime_timestamp": (NOW - timedelta(days=age)).isoformat(),
    }


def test_all_dated_fixes_are_merged_deduplicated_and_sorted():
    first = merge_history([], [fix(3, 1), fix(1, 3), fix(2, 2)], "101", 30, now=NOW)
    assert [p["position_id"] for p in first] == [1, 2, 3]
    updated = merge_history(first, [fix(2, 2), fix(4, 0)], "101", 30, now=NOW)
    assert [p["position_id"] for p in updated] == [1, 2, 3, 4]


def test_invalid_undated_future_and_expired_fixes_are_omitted():
    rows = [fix(1, 31), fix(2, -1), {"lat": 38, "lng": 24}, {**fix(3), "lat": 91}, fix(4)]
    assert [p["position_id"] for p in merge_history([], rows, "101", 30, now=NOW)] == [4]


def test_epoch_timestamp_alias_is_supported():
    row = {"id_moto_position": 1, "lat": 38, "lng": 24, "unix_time_ms": int(NOW.timestamp() * 1000)}
    assert len(merge_history([], [row], "101", 30, now=NOW)) == 1


def test_retention_can_be_reduced():
    saved = merge_history([], [fix(1, 25), fix(2, 3)], "101", 30, now=NOW)
    assert [p["position_id"] for p in merge_history(saved, [], "101", 7, now=NOW)] == [2]


def test_point_limit_keeps_newest_fixes(monkeypatch):
    monkeypatch.setattr("custom_components.rideet.history.MAX_HISTORY_POINTS", 2)
    saved = merge_history([], [fix(1, 3), fix(2, 2), fix(3, 1)], "101", 30, now=NOW)
    assert [p["position_id"] for p in saved] == [2, 3]


def test_window_sampling_preserves_first_last_and_total():
    points = merge_history([], [fix(i, 10 - i) for i in range(10)], "101", 30, now=NOW)
    result = history_window(points, (NOW - timedelta(days=30)).isoformat(), NOW.isoformat(), 3)
    assert result["total"] == 10
    assert result["sampled"]
    assert len(result["points"]) == 3
    assert result["points"][0][2] == points[0]["location_time"]
    assert result["points"][-1][2] == points[-1]["location_time"]


@pytest.mark.parametrize(
    "start,end",
    [
        ("bad", NOW.isoformat()),
        (NOW.isoformat(), "2020-01-01T00:00:00Z"),
        ("2026-10-19", NOW.isoformat()),
    ],
)
def test_invalid_window_is_rejected(start, end):
    with pytest.raises(ValueError):
        history_window([], start, end, 10)


def test_gps_availability_matches_inclusive_map_window():
    points = merge_history([], [fix(i, 7 - i) for i in range(7)], "101", 30, now=NOW)

    def interval(first, last):
        return {
            "start": (NOW - timedelta(days=first)).isoformat(),
            "end": (NOW - timedelta(days=last)).isoformat(),
        }

    for first, last, expected in [(11, 8, 0), (8, 7, 1), (6, 3, 4), (1, 0, 1), (0.5, 0, 0)]:
        row = interval(first, last)
        assert gps_count(points, row) == history_window(points, **row, limit=2)["total"] == expected
    assert gps_count(points, {}) == 0
    assert gps_count(points, interval(1, 2)) == 0
    assert gps_count([], interval(7, 1)) == 0
