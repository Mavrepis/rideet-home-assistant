"""GPS tracker entities displayed on the Home Assistant map."""

from homeassistant.components.device_tracker import SourceType, TrackerEntity

from .entity import RideetEntity, async_add_vehicles

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_vehicles(entry, entry.runtime_data, async_add_entities, RideetTracker)


class RideetTracker(RideetEntity, TrackerEntity):
    """A vehicle's last reported GPS fix, with HA zone detection."""

    _attr_name = None
    _attr_icon = "mdi:motorbike"
    _attr_entity_category = None

    def __init__(self, coordinator, vehicle_id: str) -> None:
        super().__init__(coordinator, vehicle_id, "location")

    @property
    def source_type(self) -> SourceType:
        return SourceType.GPS

    @property
    def latitude(self) -> float | None:
        return self.position.get("latitude")

    @property
    def longitude(self) -> float | None:
        return self.position.get("longitude")

    @property
    def location_accuracy(self) -> float:
        # 0 is HA's required default for unspecified accuracy. The raw GPS
        # accuracy attribute is included only if Rideet actually supplied it.
        return self.position.get("gps_accuracy", 0.0)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            key: value
            for key, value in self.position.items()
            if key not in ("latitude", "longitude")
        }
