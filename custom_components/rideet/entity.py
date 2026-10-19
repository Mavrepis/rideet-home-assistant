"""Shared entity identity and dynamic vehicle discovery."""

from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RideetCoordinator, VehicleState


class RideetEntity(CoordinatorEntity[RideetCoordinator]):
    """Base entity whose identity is scoped to an account and vehicle."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RideetCoordinator, vehicle_id: str, suffix: str) -> None:
        super().__init__(coordinator, context=vehicle_id)
        self.vehicle_id = vehicle_id
        self._attr_unique_id = f"{coordinator.client.uid}_{vehicle_id}_{suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.client.uid}_{vehicle_id}")},
            manufacturer="Rideet",
            model="One",
            name=coordinator.data[vehicle_id].vehicle.name,
            configuration_url="homeassistant://rideet",
        )

    @property
    def vehicle_state(self) -> VehicleState | None:
        return self.coordinator.data.get(self.vehicle_id)

    @property
    def position(self) -> dict:
        state = self.vehicle_state
        return (state.position or {}) if state else {}

    @property
    def available(self) -> bool:
        state = self.vehicle_state
        return super().available and state is not None and state.available


@callback
def async_add_vehicles(
    entry: ConfigEntry,
    coordinator: RideetCoordinator,
    async_add_entities: AddEntitiesCallback,
    factory: Callable[[RideetCoordinator, str], RideetEntity],
) -> None:
    """Add vehicles initially and after subsequent garage updates."""
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new_ids = set(coordinator.data) - known
        known.update(new_ids)
        async_add_entities(factory(coordinator, key) for key in sorted(new_ids))

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
