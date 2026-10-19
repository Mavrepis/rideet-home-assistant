"""Run integration tests in real Home Assistant, with no Rideet credentials."""

from unittest.mock import AsyncMock, patch

import pytest

from custom_components.rideet.models import Vehicle

pytest_plugins = "pytest_homeassistant_custom_component"

AUTH = {"uid": "test-account", "api_key": "public-test-key", "refresh_token": "test-refresh"}
FIX = {
    "id_moto_position": 7,
    "lat": 38.0,
    "lng": 24.0,
    "datetime_timestamp": "2026-10-18T17:00:00Z",
}


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def client():
    value = AsyncMock()
    value.uid = AUTH["uid"]
    value.export_auth = lambda: dict(AUTH)
    value.async_login.return_value = False
    value.async_vehicles.return_value = [Vehicle("101", "Test bike")]
    value.async_positions.return_value = [dict(FIX)]
    value.async_battery.return_value = []
    value.async_trips.return_value = {"sessions": [], "trips": []}
    return value


@pytest.fixture
def mock_client(client):
    with (
        patch("custom_components.rideet.config_flow.RideetClient", return_value=client),
        patch("custom_components.rideet.RideetClient", return_value=client),
    ):
        yield client
