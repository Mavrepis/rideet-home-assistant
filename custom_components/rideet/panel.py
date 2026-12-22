"""Register the local Rideet UI and authenticated, permission-scoped data API."""

from pathlib import Path

import probatio as vol
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, PANEL_URL, STATIC_URL, VERSION
from .history import gps_count, history_window
from .models import timestamp
from .performance import trip_page


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Serve only packaged assets; GPS history is never a public static file."""
    root = Path(__file__).parent
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(STATIC_URL + "/brand", str(root / "brand"), cache_headers=False),
            StaticPathConfig(STATIC_URL, str(root / "frontend"), cache_headers=False),
        ]
    )
    websocket_api.async_register_command(hass, websocket_vehicles)
    websocket_api.async_register_command(hass, websocket_history)
    websocket_api.async_register_command(hass, websocket_trips)


async def async_show_panel(hass: HomeAssistant) -> None:
    """One sidebar entry serves all configured Rideet accounts."""
    if PANEL_URL not in hass.data[frontend.DATA_PANELS]:
        await panel_custom.async_register_panel(
            hass,
            webcomponent_name="rideet-panel",
            frontend_url_path=PANEL_URL,
            sidebar_title="Rideet",
            sidebar_icon="mdi:motorbike",
            module_url=f"{STATIC_URL}/rideet-panel.js?v={VERSION}",
            require_admin=False,
        )


@callback
def async_hide_panel(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, PANEL_URL)


def _entity_id(hass, coordinator, vehicle_id):
    return er.async_get(hass).async_get_entity_id(
        "device_tracker", DOMAIN, f"{coordinator.client.uid}_{vehicle_id}_location"
    )


def _can_read(hass, connection, coordinator, vehicle_id) -> str | None:
    entity_id = _entity_id(hass, coordinator, vehicle_id)
    if entity_id and connection.user.permissions.check_entity(entity_id, POLICY_READ):
        return entity_id
    return None


def _vehicle_name(hass: HomeAssistant, entity_id: str, fallback: str) -> str:
    """Use the user's HA tracker/device name instead of the raw garage label."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry:
        if entry.name and entry.name.strip():
            return entry.name.strip()
        if entry.device_id and (device := dr.async_get(hass).async_get(entry.device_id)):
            if device.name_by_user and device.name_by_user.strip():
                return device.name_by_user.strip()
    if state := hass.states.get(entity_id):
        name = state.attributes.get("friendly_name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return fallback


@websocket_api.websocket_command({vol.Required("type"): "rideet/vehicles"})
@callback
def websocket_vehicles(hass, connection, msg):
    """Expose only vehicles whose tracker the caller is allowed to read."""
    vehicles = []
    for entry_id, coordinator in hass.data.get(DOMAIN, {}).items():
        for vehicle_id, state in (coordinator.data or {}).items():
            if not (entity_id := _can_read(hass, connection, coordinator, vehicle_id)):
                continue
            telemetry = dict(coordinator.telemetry.get(vehicle_id, {}))
            if "trips" in telemetry:
                telemetry["trips"] = {
                    key: value
                    for key, value in telemetry["trips"].items()
                    if key not in ("rides", "details", "timing_diagnostics")
                }
            vehicles.append(
                {
                    "entry_id": entry_id,
                    "vehicle_id": vehicle_id,
                    "entity_id": entity_id,
                    "name": _vehicle_name(hass, entity_id, state.vehicle.name),
                    "position": state.position,
                    "telemetry": telemetry,
                    "battery_thresholds": {
                        "red_below": coordinator.battery_red_below,
                        "green_from": coordinator.battery_green_from,
                    },
                    "tracker_last_contact": timestamp(
                        (state.vehicle.tracker_status or {}).get("last_contact_time_ms")
                    ),
                    "available": coordinator.last_update_success and state.available,
                    "history_days": coordinator.history_days,
                    "history_count": len(coordinator.cache.get(vehicle_id, {}).get("history", [])),
                }
            )
    connection.send_result(msg["id"], {"vehicles": vehicles})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "rideet/history",
        vol.Required("entry_id"): str,
        vol.Required("vehicle_id"): str,
        vol.Required("start"): str,
        vol.Required("end"): str,
        vol.Optional("limit", default=5000): vol.All(int, vol.Range(min=2, max=5000)),
    }
)
@callback
def websocket_history(hass, connection, msg):
    """Never query Rideet or bypass normal HA entity permissions for the UI."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    vehicle_id = msg["vehicle_id"]
    if coordinator is None or vehicle_id not in (coordinator.data or {}):
        connection.send_error(msg["id"], "not_found", "Rideet vehicle is unavailable")
        return
    if not _can_read(hass, connection, coordinator, vehicle_id):
        connection.send_error(msg["id"], "unauthorized", "No permission to read this vehicle")
        return
    try:
        result = history_window(
            coordinator.cache.get(vehicle_id, {}).get("history", []),
            msg["start"],
            msg["end"],
            msg["limit"],
        )
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "Choose a valid time range")
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "rideet/trips",
        vol.Required("entry_id"): str,
        vol.Required("vehicle_id"): str,
        vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0)),
        vol.Optional("limit", default=12): vol.All(int, vol.Range(min=1, max=50)),
        vol.Optional("trip_id"): vol.All(str, vol.Length(min=1, max=128)),
        vol.Optional("session_offset", default=0): vol.All(int, vol.Range(min=0)),
    }
)
@callback
def websocket_trips(hass, connection, msg):
    """Only serve rides belonging to a tracker this user can read."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    vehicle_id = msg["vehicle_id"]
    if coordinator is None or vehicle_id not in (coordinator.data or {}):
        connection.send_error(msg["id"], "not_found", "Rideet vehicle is unavailable")
        return
    if not _can_read(hass, connection, coordinator, vehicle_id):
        connection.send_error(msg["id"], "unauthorized", "No permission to read this vehicle")
        return
    item = coordinator.telemetry.get(vehicle_id, {})
    if item.get("trips_status") != "ok":
        connection.send_error(msg["id"], "unavailable", "Trip summaries are unavailable")
        return
    try:
        page = trip_page(
            item["trips"], msg["offset"], msg["limit"], msg.get("trip_id"), msg["session_offset"]
        )
    except ValueError:
        connection.send_error(msg["id"], "not_found", "Trip no longer available")
        return
    # Availability follows current GPS retention, independent of trip polling.
    # Return counts only. Avoid mutating cached rows or preloading coordinates.
    points = coordinator.cache.get(vehicle_id, {}).get("history", [])
    for collection in ("rides", "sessions"):
        page[collection] = [
            {**row, "gps_count": gps_count(points, row)} for row in page[collection]
        ]
    connection.send_result(msg["id"], page)
