"""Unofficial Rideet One location integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .api import RideetClient
from .const import CONF_AUTH, DOMAIN
from .coordinator import RideetCoordinator
from .panel import async_hide_panel, async_setup_panel, async_show_panel

PLATFORMS = [Platform.DEVICE_TRACKER, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    await async_setup_panel(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Restore renewable credentials and start the account coordinator."""
    client = RideetClient(async_get_clientsession(hass), dict(entry.data[CONF_AUTH]))

    @callback
    def save_auth(auth: dict) -> None:
        if auth != entry.data.get(CONF_AUTH):
            hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_AUTH: auth})

    client.on_auth_update = save_auth
    coordinator = RideetCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hass.data[DOMAIN][entry.entry_id] = coordinator
    await async_show_panel(hass)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply only options changes; token rotations do not reload the integration."""
    from datetime import timedelta

    from .const import (
        CONF_BATTERY_GREEN_FROM,
        CONF_BATTERY_RED_BELOW,
        CONF_HISTORY_DAYS,
        CONF_POLL_INTERVAL,
        DEFAULT_BATTERY_GREEN_FROM,
        DEFAULT_BATTERY_RED_BELOW,
        DEFAULT_HISTORY_DAYS,
        DEFAULT_POLL_INTERVAL,
    )

    coordinator: RideetCoordinator = entry.runtime_data
    coordinator.update_interval = timedelta(
        seconds=entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
    )
    coordinator.history_days = entry.options.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
    coordinator.battery_red_below = entry.options.get(
        CONF_BATTERY_RED_BELOW, DEFAULT_BATTERY_RED_BELOW
    )
    coordinator.battery_green_from = entry.options.get(
        CONF_BATTERY_GREEN_FROM, DEFAULT_BATTERY_GREEN_FROM
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_save_cache()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            async_hide_panel(hass)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete this account's cached location data when it is removed."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True).async_remove()
