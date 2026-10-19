"""Exercise response-format and stale-fix edge cases with synthetic positions."""

import pytest

from custom_components.rideet.models import (
    decode_firestore,
    normalize_position,
    timestamp,
    update_position,
)


@pytest.mark.parametrize(
    "value", [None, True, "nonsense", "2026-10-18T17:00:00", float("nan"), 10**30]
)
def test_invalid_time_is_not_invented(value):
    assert timestamp(value) is None


@pytest.mark.parametrize(
    "value",
    [1792342800, 1792342800000, 1792342800000000, "1792342800000", "2026-10-18T20:00:00+03:00"],
)
def test_timestamp_units_and_offsets(value):
    assert timestamp(value) == "2026-10-18T17:00:00+00:00"


@pytest.mark.parametrize(
    "lat,lng", [(True, 24), (91, 24), (38, -181), (None, 24), ("nan", 24), (38, "inf")]
)
def test_invalid_coordinates(lat, lng):
    assert normalize_position({"lat": lat, "lng": lng}, "101") is None


def test_zero_is_valid_and_unknown_accuracy_is_omitted():
    result = normalize_position({"lat": 0, "lng": "0"}, "101")
    assert result["latitude"] == result["longitude"] == 0
    assert "gps_accuracy" not in result


def test_incremental_cache_does_not_replace_newer_fix():
    original = {
        "lat": 38,
        "lng": 24,
        "datetime_timestamp": "2026-10-18T17:00:00Z",
        "id_moto_position": 10,
    }
    cache = update_position([original], "101", {})
    old = {
        **original,
        "lat": 39,
        "datetime_timestamp": "2026-10-18T16:00:00Z",
        "id_moto_position": 11,
    }
    invalid = {"lat": "nan", "lng": 24, "id_moto_position": 12}
    updated = update_position([old, invalid], "101", cache)
    assert updated["cursor"] == 12
    assert updated["position"]["latitude"] == 38
    assert updated["position"]["position_id"] == 10
    assert update_position([], "101", updated)["position"]["latitude"] == 38


def test_naive_datetime_is_labelled_unparsed():
    value = normalize_position(
        {"lat": 38, "lng": 24, "datetime_timestamp": "2026-10-18 17:00:00"}, "101"
    )
    assert "location_time" not in value
    assert value["location_time_unparsed"] == "2026-10-18 17:00:00"


def test_firestore_decode():
    assert decode_firestore(
        {
            "mapValue": {
                "fields": {"twoFA": {"mapValue": {"fields": {"enabled": {"booleanValue": True}}}}}
            }
        }
    ) == {"twoFA": {"enabled": True}}
