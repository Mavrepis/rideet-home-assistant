"""Expose GPS, battery, records and latest ride measurements."""

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .entity import RideetEntity, async_add_vehicles

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_vehicles(entry, entry.runtime_data, async_add_entities, RideetLocationTime)
    for key, unit in (
        ("top_speed_kmh", "km/h"),
        ("max_lean_degrees", "°"),
        ("max_acceleration_g", "g"),
        ("max_braking_g", "g"),
        ("trip_count", None),
        ("battery_voltage", "V"),
        ("latest_distance_km", "km"),
        ("latest_duration_s", "s"),
        ("latest_average_speed_kmh", "km/h"),
        ("latest_top_speed_kmh", "km/h"),
        ("latest_max_lean_degrees", "°"),
        ("latest_max_acceleration_g", "g"),
        ("latest_max_braking_g", "g"),
    ):
        async_add_vehicles(
            entry,
            entry.runtime_data,
            async_add_entities,
            lambda coordinator, vehicle_id, key=key, unit=unit: RideetSummarySensor(
                coordinator, vehicle_id, key, unit
            ),
        )


class RideetLocationTime(RideetEntity, SensorEntity):
    """Timestamp sensor allowing users to detect an old GPS fix."""

    _attr_translation_key = "last_location"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, vehicle_id: str) -> None:
        super().__init__(coordinator, vehicle_id, "last_location")

    @property
    def native_value(self) -> datetime | None:
        value = self.position.get("location_time")
        return datetime.fromisoformat(value) if value else None


class RideetSummarySensor(RideetEntity, SensorEntity):
    """A read-only value from cloud trip summaries or a dated voltage sample."""

    def __init__(self, coordinator, vehicle_id: str, key: str, unit: str | None) -> None:
        super().__init__(coordinator, vehicle_id, key)
        self.key = key
        self._attr_translation_key = key
        self._attr_native_unit_of_measurement = unit
        if key == "battery_voltage":
            self._attr_device_class = SensorDeviceClass.VOLTAGE
        elif key == "latest_distance_km":
            self._attr_device_class = SensorDeviceClass.DISTANCE
        elif key == "latest_duration_s":
            self._attr_device_class = SensorDeviceClass.DURATION
        elif key in ("top_speed_kmh", "latest_top_speed_kmh", "latest_average_speed_kmh"):
            self._attr_device_class = SensorDeviceClass.SPEED
        self._attr_suggested_display_precision = 2 if unit in ("g", "V", "km") else 0

    @property
    def available(self) -> bool:
        # Trip data and GPS availability are independent. A GPS request failure
        # does not invalidate a successfully fetched performance summary.
        item = self.coordinator.telemetry.get(self.vehicle_id, {})
        status = "battery_status" if self.key == "battery_voltage" else "trips_status"
        return self.vehicle_state is not None and item.get(status) == "ok"

    @property
    def native_value(self) -> float | int | None:
        item = self.coordinator.telemetry.get(self.vehicle_id, {})
        if self.key == "battery_voltage":
            return (item.get("battery") or {}).get("voltage")
        trips = item.get("trips", {})
        if self.key.startswith("latest_"):
            rides = trips.get("rides")
            if not rides or not rides[0]["start"]:
                return None
            return rides[0].get(self.key.removeprefix("latest_"))
        return trips.get(self.key)

    @property
    def extra_state_attributes(self) -> dict:
        item = self.coordinator.telemetry.get(self.vehicle_id, {})
        if self.key == "battery_voltage":
            return {"measured_at": (item.get("battery") or {}).get("measured_at")}
        attributes = {"cloud_checked_at": item.get("trips_checked_at")}
        if self.key.startswith("latest_") and item.get("trips_status") == "ok":
            rides = item["trips"]["rides"]
            attributes["trip_start"] = rides[0]["start"] if rides else None
        if self.key == "trip_count" and item.get("trips_status") == "ok":
            summary = item["trips"]
            for key in (
                "session_count",
                "linked_session_count",
                "performance_session_count",
                "excluded_session_count",
                "performance_fields",
            ):
                attributes[key] = summary[key]
        return attributes
