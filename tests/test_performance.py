"""Validate cloud summary calculations and isolation from the GPS workflow."""

import pytest

from custom_components.rideet.api import ApiError, CannotConnect, RateLimited
from custom_components.rideet.models import Vehicle
from custom_components.rideet.performance import battery_summary, number, trip_summary

from .test_integration import entity_id, make_entry

SESSION = {
    "id_session": 1,
    "id_user_garage": 101,
    "exclude_from_max_values": 0,
    "top_speed": 120,
    "max_pos_lean_angle": 30,
    "max_neg_lean_angle": -42,
    "max_acceleration": 0.65,
    "max_deceleration": -0.82,
}
TRIP = {
    "id_trip": 9,
    "id_user_garage": 101,
    "title": "Evening ride",
    "distance_m": 12345,
    "duration_s": 3200,
    "start_unix_time_ms": 1792342800000,
    "stop_unix_time_ms": 1792346000000,
}
BATTERY = {"id_user_garage": 101, "voltage_mv": 12670, "unix_time_ms": 1792342800000}


def test_vehicle_filtering_deduplication_and_exclusions():
    result = trip_summary(
        {
            "sessions": [
                SESSION,
                SESSION,
                {**SESSION, "id_session": 2, "top_speed": 200, "exclude_from_max_values": 1},
                {**SESSION, "id_user_garage": 202, "top_speed": 250},
            ],
            "trips": [TRIP, TRIP, {**TRIP, "id_trip": 10, "id_user_garage": 202}],
        },
        "101",
    )
    assert result["session_count"] == 2
    assert result["performance_session_count"] == 1
    assert result["trip_count"] == 1
    assert result["top_speed_kmh"] == 120
    assert result["max_lean_degrees"] == 42
    assert result["max_acceleration_g"] == 0.65
    assert result["max_braking_g"] == 0.82
    assert result["recent_trips"][0]["distance_km"] == 12.345
    assert result["recent_trips"][0]["duration_s"] == 3200


def test_empty_missing_and_zero_values_are_distinct():
    empty = trip_summary({"sessions": [], "trips": []}, "101")
    assert empty["top_speed_kmh"] is None
    assert empty["trip_count"] == 0
    result = trip_summary(
        {
            "sessions": [
                {
                    **SESSION,
                    "top_speed": 0,
                    "max_acceleration": "NaN",
                    "max_neg_lean_angle": None,
                    "max_pos_lean_angle": True,
                }
            ],
            "trips": [],
        },
        "101",
    )
    assert result["top_speed_kmh"] == 0
    assert result["max_acceleration_g"] is None
    assert result["max_lean_degrees"] is None
    # Missing exclusion flag is not evidence the session should count.
    result = trip_summary(
        {"sessions": [{"id_session": 2, "id_user_garage": 101, "top_speed": 999}], "trips": []},
        "101",
    )
    assert result["top_speed_kmh"] is None


@pytest.mark.parametrize("value", [None, True, float("inf"), "nan", {}, "oops"])
def test_invalid_numbers(value):
    assert number(value) is None


def test_battery_uses_latest_dated_reading_for_this_vehicle():
    assert (
        battery_summary(
            [
                BATTERY,
                {**BATTERY, "unix_time_ms": 1792342900000, "voltage_mv": "12800"},
                {
                    **BATTERY,
                    "unix_time_ms": 1792343000000,
                    "id_user_garage": 202,
                    "voltage_mv": 99999,
                },
                {**BATTERY, "unix_time_ms": "bad", "voltage_mv": 99999},
            ],
            "101",
        )["voltage"]
        == 12.8
    )
    assert battery_summary([], "101") is None


async def setup_telemetry(hass, client):
    client.async_vehicles.return_value = [Vehicle("101", "Test bike", "77")]
    client.async_trips.return_value = {"sessions": [SESSION], "trips": [TRIP]}
    client.async_battery.return_value = [BATTERY]
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_summary_sensors_and_fifteen_minute_polling(hass, mock_client):
    entry = await setup_telemetry(hass, mock_client)
    top = hass.states.get(entity_id(hass, "sensor", suffix="top_speed_kmh"))
    assert float(top.state) == 120
    assert top.attributes["unit_of_measurement"] == "km/h"
    voltage = hass.states.get(entity_id(hass, "sensor", suffix="battery_voltage"))
    assert float(voltage.state) == 12.67
    assert voltage.attributes["measured_at"]
    mock_client.async_trips.assert_awaited_once_with("77")
    await entry.runtime_data.async_refresh()
    mock_client.async_trips.assert_awaited_once()
    mock_client.async_battery.assert_awaited_once()
    entry.runtime_data._next_telemetry = 0
    await entry.runtime_data.async_refresh()
    assert mock_client.async_trips.await_count == 2


@pytest.mark.parametrize(
    "error", [ApiError(403), ApiError(404), CannotConnect(), RateLimited(1800)]
)
async def test_optional_failure_preserves_gps_and_does_not_reauthenticate(hass, mock_client, error):
    mock_client.async_trips.side_effect = error
    entry = await setup_telemetry(hass, mock_client)
    assert hass.states.get(entity_id(hass, "device_tracker")).state not in (
        "unavailable",
        "unknown",
    )
    assert hass.states.get(entity_id(hass, "sensor", suffix="top_speed_kmh")).state == "unavailable"
    assert not hass.config_entries.flow.async_progress()
    await entry.runtime_data.async_refresh()
    mock_client.async_trips.assert_awaited_once()


async def test_empty_data_produces_unknown_instead_of_fake_zero(hass, mock_client):
    mock_client.async_vehicles.return_value = [Vehicle("101", "Test bike", "77")]
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", suffix="top_speed_kmh")).state == "unknown"
    assert hass.states.get(entity_id(hass, "sensor", suffix="battery_voltage")).state == "unknown"
    assert hass.states.get(entity_id(hass, "sensor", suffix="trip_count")).state == "0"


def test_battery_api_vehicle_identifier_and_millivolts():
    """The mobile app maps API id_user_moto to its local garage ID."""
    result = battery_summary(
        [
            {
                "id_moto_batt_info": 12,
                "id_user_moto": 101,
                "unix_time_ms": 1792393320000,
                "voltage_mv": 12300,
            },
            {
                "id_moto_batt_info": 13,
                "id_user_moto": 202,
                "unix_time_ms": 1792393380000,
                "voltage_mv": 99000,
            },
        ],
        "101",
    )
    assert result == {"voltage": 12.3, "measured_at": "2026-10-19T07:02:00+00:00"}


def test_battery_rejects_missing_or_conflicting_vehicle_identifiers():
    base = {"unix_time_ms": 1792393320000, "voltage_mv": 12300}
    assert battery_summary([base], "101") is None
    assert battery_summary([{**base, "id_user_moto": 202, "id_user_garage": 101}], "101") is None
    assert (
        battery_summary([{**base, "id_user_moto": 101, "id_user_garage": "101"}], "101")["voltage"]
        == 12.3
    )
