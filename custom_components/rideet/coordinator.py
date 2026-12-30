"""Poll once per account and keep incremental GPS cursors across restarts."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, InvalidAuth, RateLimited, RideetClient, RideetError
from .const import (
    CONF_BATTERY_GREEN_FROM,
    CONF_BATTERY_RED_BELOW,
    CONF_HISTORY_DAYS,
    CONF_POLL_INTERVAL,
    DEFAULT_BATTERY_GREEN_FROM,
    DEFAULT_BATTERY_RED_BELOW,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
)
from .history import merge_history
from .maintenance import Maintenance
from .models import Vehicle, position_id, update_position
from .performance import battery_summary, trip_summary

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class VehicleState:
    """One vehicle's last known fix and current cloud availability."""

    vehicle: Vehicle
    position: dict[str, Any] | None
    available: bool = True


class RideetCoordinator(DataUpdateCoordinator[dict[str, VehicleState]]):
    """Handle token renewal, multiple vehicles, and API failures."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: RideetClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
            ),
        )
        self.client = client
        self.maintenance = Maintenance(client)
        self.cache: dict[str, dict] = {}
        self.telemetry: dict[str, dict] = {}
        # Account-wide counts belong only in admin diagnostics, never the vehicle panel.
        self.trip_row_counts: dict[str, dict[str, int]] = {}
        self._next_telemetry = 0.0
        self.battery_red_below = entry.options.get(
            CONF_BATTERY_RED_BELOW, DEFAULT_BATTERY_RED_BELOW
        )
        self.battery_green_from = entry.options.get(
            CONF_BATTERY_GREEN_FROM, DEFAULT_BATTERY_GREEN_FROM
        )
        self.history_days = entry.options.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)

    async def _async_setup(self) -> None:
        stored = await self.store.async_load()
        if isinstance(stored, dict) and isinstance(stored.get("positions"), dict):
            self.cache = {
                key: value for key, value in stored["positions"].items() if isinstance(value, dict)
            }

    async def _async_update_data(self) -> dict[str, VehicleState]:
        try:
            vehicles = await self.client.async_vehicles()
            result: dict[str, VehicleState] = {}
            errors: list[RideetError] = []
            for vehicle in vehicles:
                cached = self.cache.get(vehicle.id, {})
                # Upgrade old caches with one read from cursor 0, importing only
                # the historical fixes this known read-only endpoint returns.
                cursor = (
                    (position_id(cached.get("cursor")) or 0)
                    if cached.get("history_initialized")
                    else 0
                )
                try:
                    rows = await self.client.async_positions(vehicle.id, cursor)
                except InvalidAuth, RateLimited:
                    raise
                except ApiError as err:
                    # A removed vehicle must not prevent other vehicles from updating.
                    errors.append(err)
                    result[vehicle.id] = VehicleState(vehicle, cached.get("position"), False)
                except RideetError as err:
                    errors.append(err)
                    result[vehicle.id] = VehicleState(vehicle, cached.get("position"), False)
                else:
                    self.cache[vehicle.id] = update_position(rows, vehicle.id, cached)
                    previous = list(cached.get("history", []))
                    if isinstance(cached.get("position"), dict):
                        previous.append(cached["position"])
                    self.cache[vehicle.id]["history"] = merge_history(
                        previous, rows, vehicle.id, self.history_days
                    )
                    self.cache[vehicle.id]["history_initialized"] = True
                    result[vehicle.id] = VehicleState(vehicle, self.cache[vehicle.id]["position"])
            if vehicles and len(errors) == len(vehicles):
                raise errors[0]
            await self._async_update_telemetry(vehicles)
            self.telemetry = {key: value for key, value in self.telemetry.items() if key in result}
            # Drop private cached coordinates for vehicles no longer in this garage.
            self.cache = {key: value for key, value in self.cache.items() if key in result}
            await self.store.async_save({"positions": self.cache})
            return result
        except InvalidAuth:
            raise ConfigEntryAuthFailed("Rideet login expired; sign in again") from None
        except RateLimited as err:
            raise UpdateFailed(
                "Rideet requested a slower polling rate", retry_after=err.retry_after
            ) from None
        except RideetError as err:
            raise UpdateFailed(str(err)) from None

    async def _async_update_telemetry(self, vehicles: list[Vehicle]) -> None:
        """Optional cloud summaries refresh at most every 15 minutes.

        A missing subscription, changed endpoint or empty trip diary must never
        disable GPS tracking. These reads do not command or wake the device.
        """
        if time.monotonic() < self._next_telemetry:
            return
        self._next_telemetry = time.monotonic() + 900
        checked = datetime.now(UTC).isoformat()
        groups = {vehicle.user_id for vehicle in vehicles if vehicle.user_id}
        self.trip_row_counts.clear()
        for user_id in groups:
            try:
                data = await self.client.async_trips(user_id)
            except RateLimited as err:
                self._next_telemetry = time.monotonic() + max(900, err.retry_after)
                for vehicle in vehicles:
                    self.telemetry.setdefault(vehicle.id, {}).update(
                        trips_status="unavailable", battery_status="unavailable"
                    )
                return
            except RideetError as err:
                for vehicle in vehicles:
                    if vehicle.user_id == user_id:
                        self.telemetry.setdefault(vehicle.id, {})["trips_status"] = (
                            self._optional_status(err)
                        )
            else:
                self.trip_row_counts[user_id] = {
                    "received_trips": len(data["trips"]),
                    "received_sessions": len(data["sessions"]),
                }
                for vehicle in vehicles:
                    if vehicle.user_id == user_id:
                        self.telemetry.setdefault(vehicle.id, {}).update(
                            trips=trip_summary(data, vehicle.id),
                            trips_status="ok",
                            trips_checked_at=checked,
                        )
        for vehicle in vehicles:
            item = self.telemetry.setdefault(vehicle.id, {})
            if not vehicle.user_id:
                item["trips_status"] = "unsupported"
            try:
                rows = await self.client.async_battery(vehicle.id)
            except RateLimited as err:
                self._next_telemetry = time.monotonic() + max(900, err.retry_after)
                item["battery_status"] = "unavailable"
                return
            except RideetError as err:
                item["battery_status"] = self._optional_status(err)
            else:
                item.update(
                    battery=battery_summary(rows, vehicle.id),
                    battery_status="ok",
                    battery_checked_at=checked,
                )

    @staticmethod
    def _optional_status(error: RideetError) -> str:
        if isinstance(error, ApiError):
            if error.status == 403:
                return "restricted"
            if error.status == 404:
                return "unsupported"
        return "unavailable"

    async def async_save_cache(self) -> None:
        """Persist incremental cursors and fixes at shutdown."""
        await self.store.async_save({"positions": self.cache})
