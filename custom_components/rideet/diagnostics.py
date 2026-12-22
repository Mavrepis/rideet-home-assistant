"""Report only counts and known field names from the most recent trip poll."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .history import gps_count


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Omit account, vehicle and session identifiers, locations and measurements."""
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        return {"vehicles": []}
    vehicles = []
    for vehicle_id, state in (coordinator.data or {}).items():
        item = coordinator.telemetry.get(vehicle_id, {})
        status = item.get("trips_status", "pending")
        report = {"status": status}
        if status == "ok":
            report.update(coordinator.trip_row_counts.get(state.vehicle.user_id, {}))
            summary = item["trips"]
            report["timing"] = summary["timing_diagnostics"]
            points = coordinator.cache.get(vehicle_id, {}).get("history", [])
            report["trips_with_gps"] = sum(gps_count(points, ride) > 0 for ride in summary["rides"])
            report["sessions_with_gps"] = sum(
                gps_count(points, session) > 0
                for group in summary["details"].values()
                for session in group
            )
            report["matched_trips"] = summary["trip_count"]
            report["matched_sessions"] = summary["session_count"]
            report["linked_sessions"] = summary["linked_session_count"]
            report["eligible_sessions"] = summary["performance_session_count"]
            report["excluded_sessions"] = summary["excluded_session_count"]
            report["unclassified_sessions"] = (
                report["matched_sessions"]
                - report["eligible_sessions"]
                - report["excluded_sessions"]
            )
            report["performance_fields"] = summary["performance_fields"]
        vehicles.append(report)
    return {"vehicles": vehicles}
