"""Load real HA platforms, exercise GPS/zone states, and unload cleanly."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.rideet.api import CannotConnect, InvalidAuth, RateLimited
from custom_components.rideet.const import CONF_AUTH, DOMAIN
from custom_components.rideet.models import Vehicle

from .conftest import AUTH, FIX


def make_entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=AUTH["uid"],
        title="Rideet",
        data={"email": "rider@example.invalid", CONF_AUTH: AUTH},
    )
    entry.add_to_hass(hass)
    return entry


def entity_id(hass, platform, vehicle="101", suffix="location"):
    return er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{AUTH['uid']}_{vehicle}_{suffix}"
    )


async def test_setup_entities_zones_cache_and_unload(hass, mock_client):
    hass.config.latitude = FIX["lat"]
    hass.config.longitude = FIX["lng"]
    assert await async_setup_component(hass, "zone", {})
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    tracker_id = entity_id(hass, "device_tracker")
    state = hass.states.get(tracker_id)
    assert state.state == "home"
    assert state.attributes["latitude"] == FIX["lat"]
    assert state.attributes["longitude"] == FIX["lng"]
    assert state.attributes["location_time"] == "2026-10-18T17:00:00+00:00"
    assert state.attributes["source_type"] == "gps"
    sensor = hass.states.get(entity_id(hass, "sensor", suffix="last_location"))
    assert sensor.state == "2026-10-18T17:00:00+00:00"
    mock_client.async_positions.return_value = []
    await entry.runtime_data.async_refresh()
    assert hass.states.get(tracker_id).attributes["latitude"] == FIX["lat"]
    mock_client.async_positions.assert_awaited_with("101", 7)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(tracker_id).state == "unavailable"
    # Reload restores the last fix even if the API has no new rows.
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(tracker_id).attributes["latitude"] == FIX["lat"]
    mock_client.async_positions.assert_awaited_with("101", 7)


async def test_new_vehicles_discovered_and_missing_ones_unavailable(hass, mock_client):
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mock_client.async_vehicles.return_value = [
        Vehicle("101", "Test bike"),
        Vehicle("202", "Second bike"),
    ]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert entity_id(hass, "device_tracker", "202") is not None
    assert (
        hass.states.get(entity_id(hass, "device_tracker", "202")).attributes["latitude"]
        == FIX["lat"]
    )
    mock_client.async_vehicles.return_value = [Vehicle("202", "Second bike")]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(entity_id(hass, "device_tracker")).state == "unavailable"
    assert "101" not in entry.runtime_data.cache


async def test_empty_garage_then_new_vehicle(hass, mock_client):
    mock_client.async_vehicles.return_value = []
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mock_client.async_vehicles.return_value = [Vehicle("101", "Test bike")]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert entity_id(hass, "device_tracker") is not None


async def test_no_gps_is_unknown_until_fix_arrives(hass, mock_client):
    mock_client.async_positions.return_value = []
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    tracker_id = entity_id(hass, "device_tracker")
    assert hass.states.get(tracker_id).state == "unknown"
    mock_client.async_positions.return_value = [dict(FIX)]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(tracker_id).attributes["latitude"] == FIX["lat"]


async def test_one_vehicle_fails_without_hiding_other_vehicle(hass, mock_client):
    mock_client.async_vehicles.return_value = [
        Vehicle("101", "Test bike"),
        Vehicle("202", "Second bike"),
    ]

    async def positions(vehicle, cursor):
        if vehicle == "202":
            raise CannotConnect()
        return [dict(FIX)]

    mock_client.async_positions.side_effect = positions
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "device_tracker")).state != "unavailable"
    assert hass.states.get(entity_id(hass, "device_tracker", "202")).state == "unavailable"


async def test_temporary_failure_retries_setup(hass, mock_client):
    mock_client.async_vehicles.side_effect = CannotConnect()
    entry = make_entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_revoked_session_starts_reauth(hass, mock_client):
    mock_client.async_vehicles.side_effect = InvalidAuth()
    entry = make_entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(
        flow["context"].get("source") == "reauth"
        for flow in hass.config_entries.flow.async_progress()
    )


async def test_rate_limit_retries_setup(hass, mock_client):
    mock_client.async_vehicles.side_effect = RateLimited(600)
    entry = make_entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_options_and_rotated_tokens_do_not_reload(hass, mock_client):
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"poll_interval": 120}
    )
    assert result["data"] == {
        "poll_interval": 120,
        "history_days": 30,
        "battery_red_below": 12.0,
        "battery_green_from": 12.6,
    }
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 120
    with patch.object(hass.config_entries, "async_reload", new_callable=AsyncMock) as reload:
        mock_client.on_auth_update({**AUTH, "refresh_token": "rotated"})
        await hass.async_block_till_done()
        assert entry.data[CONF_AUTH]["refresh_token"] == "rotated"
        reload.assert_not_called()


async def test_remove_deletes_private_cache(hass, mock_client):
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    store = entry.runtime_data.store
    assert await store.async_load() is not None
    await hass.config_entries.async_remove(entry.entry_id)
    assert await store.async_load() is None
