"""Validate the sidebar, local assets, permissions and legacy-history upgrade."""

from datetime import UTC, datetime
from unittest.mock import Mock

from homeassistant.components import frontend
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component

from custom_components.rideet.const import DOMAIN, VERSION
from custom_components.rideet.models import normalize_position
from custom_components.rideet.panel import websocket_history, websocket_vehicles

from .conftest import FIX
from .test_integration import entity_id, make_entry


async def setup_entry(hass):
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_panel_registered_and_removed_with_last_account(hass, mock_client):
    entry = await setup_entry(hass)
    panel = hass.data[frontend.DATA_PANELS]["rideet"]
    assert panel.sidebar_title == "Rideet"
    assert panel.config["_panel_custom"]["module_url"].endswith(f"?v={VERSION}")
    assert not panel.require_admin
    await hass.config_entries.async_unload(entry.entry_id)
    assert "rideet" not in hass.data[frontend.DATA_PANELS]


async def test_local_assets_are_served_and_gps_is_not_public(hass, mock_client, hass_client):
    await setup_entry(hass)
    client = await hass_client()
    response = await client.get("/rideet-static/brand/icon.png")
    assert response.status == 200
    assert (await response.read()).startswith(b"\x89PNG")
    response = await client.get("/rideet-static/rideet-panel.js")
    assert response.status == 200
    assert "rideet/history" in await response.text()
    response = await client.get("/rideet-static/../history.py")
    assert response.status in (401, 404)


async def test_home_assistant_local_brand_image(hass, mock_client, hass_client):
    await setup_entry(hass)
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    response = await client.get("/api/brands/integration/rideet/icon.png")
    assert response.status == 200
    assert (await response.read()).startswith(b"\x89PNG")


async def test_registered_websocket_commands(hass, mock_client, hass_ws_client):
    entry = await setup_entry(hass)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "rideet/vehicles"})
    result = await ws.receive_json()
    assert result["success"]
    assert result["result"]["vehicles"][0]["vehicle_id"] == "101"
    await ws.send_json(
        {
            "id": 2,
            "type": "rideet/history",
            "entry_id": entry.entry_id,
            "vehicle_id": "101",
            "start": "2026-01-01T00:00:00Z",
            "end": "2027-01-01T00:00:00Z",
        }
    )
    result = await ws.receive_json()
    assert result["success"]
    assert "points" in result["result"]
    await ws.send_json(
        {
            "id": 3,
            "type": "rideet/history",
            "entry_id": entry.entry_id,
            "vehicle_id": "101",
            "start": "2026-01-01T00:00:00Z",
            "end": "2027-01-01T00:00:00Z",
            "limit": 1000000,
        }
    )
    result = await ws.receive_json()
    assert not result["success"]


async def test_history_imports_all_fixes_and_old_cache_backfills_once(hass, mock_client):
    entry = make_entry(hass)
    cached = normalize_position(FIX, "101")
    store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)
    await store.async_save({"positions": {"101": {"cursor": 7, "position": cached}}})
    now = datetime.now(UTC).isoformat()
    mock_client.async_positions.return_value = [
        {**FIX, "datetime_timestamp": now},
        {**FIX, "id_moto_position": 8, "lat": 38.1, "datetime_timestamp": now},
    ]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mock_client.async_positions.assert_awaited_with("101", 0)
    cache = entry.runtime_data.cache["101"]
    assert cache["history_initialized"]
    assert len(cache["history"]) == 2
    mock_client.async_positions.return_value = []
    await entry.runtime_data.async_refresh()
    mock_client.async_positions.assert_awaited_with("101", 8)
    assert len(entry.runtime_data.cache["101"]["history"]) == 2


async def test_permissions_filter_vehicle_list_and_protect_history(hass, mock_client):
    entry = await setup_entry(hass)
    connection = Mock()
    connection.user.permissions.check_entity.return_value = False
    websocket_vehicles(hass, connection, {"id": 1, "type": "rideet/vehicles"})
    connection.send_result.assert_called_with(1, {"vehicles": []})
    msg = {
        "id": 2,
        "type": "rideet/history",
        "entry_id": entry.entry_id,
        "vehicle_id": "101",
        "start": "2026-01-01T00:00:00Z",
        "end": "2027-01-01T00:00:00Z",
        "limit": 5000,
    }
    websocket_history(hass, connection, msg)
    connection.send_error.assert_called_with(
        2, "unauthorized", "No permission to read this vehicle"
    )
    connection.user.permissions.check_entity.return_value = True
    websocket_vehicles(hass, connection, {"id": 3, "type": "rideet/vehicles"})
    result = connection.send_result.call_args.args[1]
    assert result["vehicles"][0]["vehicle_id"] == "101"
    assert "refresh_token" not in str(result)
    websocket_history(hass, connection, {**msg, "id": 4})
    result = connection.send_result.call_args.args[1]
    assert "points" in result
    websocket_history(hass, connection, {**msg, "id": 5, "start": "bad"})
    connection.send_error.assert_called_with(5, "invalid_format", "Choose a valid time range")
    websocket_history(hass, connection, {**msg, "id": 6, "vehicle_id": "not-owned"})
    connection.send_error.assert_called_with(6, "not_found", "Rideet vehicle is unavailable")


async def test_panel_uses_renamed_tracker_and_keeps_it_after_cloud_poll(hass, mock_client):
    entry = await setup_entry(hass)
    er.async_get(hass).async_update_entity(
        entity_id(hass, "device_tracker"), name="Yamaha Tracer 7"
    )
    await hass.async_block_till_done()
    connection = Mock()
    connection.user.permissions.check_entity.return_value = True
    websocket_vehicles(hass, connection, {"id": 1, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["name"] == "Yamaha Tracer 7"
    await entry.runtime_data.async_refresh()
    websocket_vehicles(hass, connection, {"id": 2, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["name"] == "Yamaha Tracer 7"


async def test_panel_uses_renamed_device_and_prefers_explicit_tracker_name(hass, mock_client):
    await setup_entry(hass)
    registry = er.async_get(hass)
    tracker = registry.async_get(entity_id(hass, "device_tracker"))
    dr.async_get(hass).async_update_device(tracker.device_id, name_by_user="Yamaha Tracer 7")
    await hass.async_block_till_done()
    connection = Mock()
    connection.user.permissions.check_entity.return_value = True
    websocket_vehicles(hass, connection, {"id": 1, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["name"] == "Yamaha Tracer 7"
    registry.async_update_entity(tracker.entity_id, name="Touring bike")
    await hass.async_block_till_done()
    websocket_vehicles(hass, connection, {"id": 2, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["name"] == "Touring bike"


async def test_panel_name_falls_back_when_tracker_state_is_missing(hass, mock_client):
    await setup_entry(hass)
    hass.states.async_remove(entity_id(hass, "device_tracker"))
    connection = Mock()
    connection.user.permissions.check_entity.return_value = True
    websocket_vehicles(hass, connection, {"id": 1, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["name"] == "Test bike"


async def test_battery_threshold_options_validate_and_update_dashboard_without_reload(
    hass, mock_client
):
    entry = await setup_entry(hass)
    coordinator = entry.runtime_data
    connection = Mock()
    connection.user.permissions.check_entity.return_value = True
    websocket_vehicles(hass, connection, {"id": 1, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["battery_thresholds"] == {
        "red_below": 12.0,
        "green_from": 12.6,
    }
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "poll_interval": 300,
            "history_days": 30,
            "battery_red_below": 12.5,
            "battery_green_from": 12.4,
        },
    )
    assert result["errors"] == {"base": "invalid_battery_thresholds"}
    assert not entry.options
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "poll_interval": 300,
            "history_days": 30,
            "battery_red_below": 12.1,
            "battery_green_from": 12.7,
        },
    )
    await hass.async_block_till_done()
    assert entry.runtime_data is coordinator
    websocket_vehicles(hass, connection, {"id": 2, "type": "rideet/vehicles"})
    assert connection.send_result.call_args.args[1]["vehicles"][0]["battery_thresholds"] == {
        "red_below": 12.1,
        "green_from": 12.7,
    }
    mock_client.async_battery.assert_awaited_once()
