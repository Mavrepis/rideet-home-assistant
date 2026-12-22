"""Test real aiohttp requests with fake Rideet/Firebase responses."""

from unittest.mock import Mock
from urllib.parse import quote

import pytest
from aiohttp import ClientResponse, ClientSession
from aioresponses import aioresponses

from custom_components.rideet.api import (
    ApiError,
    CannotConnect,
    InvalidAuth,
    InvalidCode,
    RateLimited,
    RideetClient,
    RideetError,
    UnsupportedMFA,
)
from custom_components.rideet.const import FUNCTION_BASE, PUBLIC_CONFIG, REST_BASE

from .conftest import AUTH, FIX

LOGIN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=public-test-key"
)
REFRESH_URL = "https://securetoken.googleapis.com/v1/token?key=public-test-key"
PROFILE = (
    "https://firestore.googleapis.com/v1/projects/rideetapp/databases/(default)/documents/users/"
    + quote(AUTH["uid"])
)
LOGIN_REPLY = {
    "localId": AUTH["uid"],
    "idToken": "test-id",
    "refreshToken": AUTH["refresh_token"],
    "expiresIn": "3600",
}
TOKEN_REPLY = {
    "user_id": AUTH["uid"],
    "id_token": "test-id-refreshed",
    "refresh_token": "rotated-refresh",
    "expires_in": "3600",
}


@pytest.fixture
def http(monkeypatch):
    # aioresponses 0.7.9 predates aiohttp 3.14's required stream_writer kwarg.
    # Adapt only the test response constructor; production aiohttp is untouched.
    def response(method, url, **kwargs):
        kwargs.setdefault("stream_writer", Mock(output_size=0))
        return ClientResponse(method, url, **kwargs)

    monkeypatch.setattr("aioresponses.core.ClientResponse", response)
    with aioresponses() as responses:
        yield responses


def mock_api_auth(http):
    http.get(
        PROFILE + "/private/api",
        payload={
            "fields": {
                "email": {"stringValue": "secondary@example.invalid"},
                "password": {"stringValue": "secondary-secret"},
            }
        },
    )
    http.post(REST_BASE + "/auth/signin", payload={"token": "test-rideet-token", "exp": 9999999999})


def mock_password_login(http, verify=False):
    http.get(PUBLIC_CONFIG, payload={"projectId": "rideetapp", "apiKey": AUTH["api_key"]})
    http.post(LOGIN_URL, payload=LOGIN_REPLY)
    http.get(
        PROFILE,
        payload={
            "fields": {"twoFA": {"mapValue": {"fields": {"enabled": {"booleanValue": verify}}}}}
        },
    )


async def test_login_and_garage_filtering(http):
    async with ClientSession() as session:
        mock_password_login(http)
        mock_api_auth(http)
        http.get(
            REST_BASE + "/user/motorcycles/data",
            payload={
                "garage": [
                    {"id_user_garage": 101, "name": "First bike", "id_rideet_box": 9},
                    {"id_user_garage": 202, "model": "Second bike", "id_rideet_box": 10},
                    {"id_user_garage": 303, "id_rideet_box": "0"},
                    {"id_user_garage": "../bad", "id_rideet_box": 9},
                ]
            },
        )
        client = RideetClient(session)
        assert not await client.async_login("rider@example.invalid", "ordinary-secret")
        vehicles = await client.async_vehicles()
        assert [v.id for v in vehicles] == ["101", "202"]
        assert client.export_auth() == AUTH
        assert "secret" not in str(client.auth)


async def test_restart_renews_firebase_and_persists_rotation_before_failure(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        http.get(PROFILE + "/private/api", status=503)
        client = RideetClient(session, AUTH)
        client.on_auth_update = Mock()
        with pytest.raises(CannotConnect):
            await client.async_vehicles()
        client.on_auth_update.assert_called_once_with({**AUTH, "refresh_token": "rotated-refresh"})


async def test_email_verification_and_rotated_refresh(http):
    async with ClientSession() as session:
        mock_password_login(http, verify=True)
        http.post(FUNCTION_BASE + "/onSignInSuccess", body="OK", content_type="text/plain")
        http.post(FUNCTION_BASE + "/verify2FACode", body="OK", content_type="text/plain")
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        client = RideetClient(session)
        assert await client.async_login("rider@example.invalid", "ordinary-secret")
        with pytest.raises(InvalidAuth):
            client.export_auth()
        await client.async_verify_code("123456")
        assert client.export_auth()["refresh_token"] == "rotated-refresh"


async def test_bad_code_does_not_persist_partial_login(http):
    async with ClientSession() as session:
        mock_password_login(http, verify=True)
        http.post(FUNCTION_BASE + "/onSignInSuccess", payload={})
        http.post(FUNCTION_BASE + "/verify2FACode", status=400)
        client = RideetClient(session)
        assert await client.async_login("rider@example.invalid", "ordinary-secret")
        with pytest.raises(InvalidCode):
            await client.async_verify_code("123456")
        with pytest.raises(InvalidAuth):
            client.export_auth()


async def test_expired_api_token_retries_once(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        http.get(REST_BASE + "/user/motorcycles/data", status=401)
        mock_api_auth(http)
        http.get(REST_BASE + "/user/motorcycles/data", payload={"data": {"garage": []}})
        client = RideetClient(session, AUTH)
        assert await client.async_vehicles() == []


async def test_repeated_rejection_becomes_reauth(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        for _ in range(2):
            mock_api_auth(http)
            http.get(REST_BASE + "/user/motorcycles/data", status=403)
        with pytest.raises(InvalidAuth):
            await RideetClient(session, AUTH).async_vehicles()


async def test_incremental_positions_request(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        http.get(
            REST_BASE + "/security/101/position-info/123", payload={"data": {"position_info": []}}
        )
        assert await RideetClient(session, AUTH).async_positions("101", 123) == []


async def test_revoked_refresh_token(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, status=400, payload={"error": {"message": "TOKEN_EXPIRED"}})
        with pytest.raises(InvalidAuth):
            await RideetClient(session, AUTH).async_vehicles()


async def test_mfa_does_not_become_an_authenticated_account(http):
    async with ClientSession() as session:
        http.get(PUBLIC_CONFIG, payload={"projectId": "rideetapp", "apiKey": AUTH["api_key"]})
        http.post(LOGIN_URL, payload={"mfaPendingCredential": "mfa-secret"})
        with pytest.raises(UnsupportedMFA):
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")


async def test_public_config_project_is_checked_before_sending_password(http):
    async with ClientSession() as session:
        http.get(PUBLIC_CONFIG, payload={"projectId": "wrong-project", "apiKey": "wrong-key"})
        with pytest.raises(RideetError):
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")
        assert len(http.requests) == 1


async def test_rate_limit_honors_retry_after(http):
    async with ClientSession() as session:
        http.get(PUBLIC_CONFIG, status=429, headers={"Retry-After": "600"})
        with pytest.raises(RateLimited) as caught:
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")
        assert caught.value.retry_after == 600


async def test_redirect_is_rejected_instead_of_forwarding_secrets(http):
    async with ClientSession() as session:
        http.get(PUBLIC_CONFIG, status=302, headers={"Location": "https://example.invalid/"})
        with pytest.raises(ApiError) as caught:
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")
        assert caught.value.status == 302
        assert len(http.requests) == 1


async def test_errors_do_not_include_response_secrets(http):
    async with ClientSession() as session:
        http.get(
            PUBLIC_CONFIG,
            status=400,
            payload={"error": {"message": "INVALID_REQUEST : secret-account-data"}},
        )
        with pytest.raises(ApiError) as caught:
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")
        assert "secret" not in str(caught.value)
        assert caught.value.code == "INVALID_REQUEST"


@pytest.mark.parametrize(
    "code", ["INVALID_LOGIN_CREDENTIALS", "INVALID_PASSWORD", "EMAIL_NOT_FOUND"]
)
async def test_bad_password_is_invalid_auth(http, code):
    async with ClientSession() as session:
        http.get(PUBLIC_CONFIG, payload={"projectId": "rideetapp", "apiKey": AUTH["api_key"]})
        http.post(LOGIN_URL, status=400, payload={"error": {"message": code}})
        with pytest.raises(InvalidAuth):
            await RideetClient(session).async_login("rider@example.invalid", "ordinary-secret")


@pytest.mark.parametrize("with_ride", [False, True])
async def test_full_ha_setup_with_http_responses(hass, http, with_ride):
    """Exercise the entire login → saved token → restarted client → GPS path."""
    from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
    from homeassistant.data_entry_flow import FlowResultType
    from homeassistant.helpers import entity_registry as er

    from custom_components.rideet.const import CONF_AUTH, DOMAIN

    mock_password_login(http)
    mock_api_auth(http)
    http.get(
        REST_BASE + "/user/motorcycles/data",
        payload={
            "garage": [
                {"id_user_garage": 101, "id_user": 77, "name": "HTTP test bike", "id_rideet_box": 9}
            ]
        },
        repeat=True,
    )
    http.post(REFRESH_URL, payload=TOKEN_REPLY)
    mock_api_auth(http)
    http.get(
        REST_BASE + "/security/101/position-info/0", payload={"data": {"position_info": [FIX]}}
    )
    snapshot = {"sessions": [], "trips": []}
    if with_ride:
        snapshot["trips"].append({"id_trip": 11, "id_user_moto": "101"})
        snapshot["sessions"].append(
            {
                "id_session": 12,
                "id_user_moto": 101,
                "exclude_from_max_values": "0",
                "top_speed": "105",
                "max_neg_lean_angle": -30,
                "max_pos_lean_angle": 24,
                "max_acceleration": 0.53,
                "max_deceleration": -0.74,
            }
        )
    http.get(REST_BASE + "/trips/77", payload={"data": snapshot})
    http.get(
        REST_BASE + "/box/101/moto-battery-last?id_moto_batt_last=0",
        payload={
            "data": {
                "moto_batt_info": [
                    {
                        "id_moto_batt_info": 12,
                        "id_user_moto": 101,
                        "unix_time_ms": 1792393320000,
                        "voltage_mv": 12300,
                    }
                ]
            }
        },
    )
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"email": "rider@example.invalid", "password": "ordinary-secret"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_AUTH]["refresh_token"] == "rotated-refresh"
    entity_id = er.async_get(hass).async_get_entity_id(
        "device_tracker", DOMAIN, f"{AUTH['uid']}_101_location"
    )
    state = hass.states.get(entity_id)
    assert state.attributes["latitude"] == FIX["lat"]
    assert state.attributes["longitude"] == FIX["lng"]
    assert "ordinary-secret" not in str(entry.data)
    battery_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{AUTH['uid']}_101_battery_voltage"
    )
    battery = hass.states.get(battery_id)
    assert battery.state == "12.3"
    assert battery.attributes["measured_at"] == "2026-10-19T07:02:00+00:00"
    for key, expected in {
        "trip_count": 1,
        "top_speed_kmh": 105,
        "max_lean_degrees": 30,
        "max_acceleration_g": 0.53,
        "max_braking_g": 0.74,
    }.items():
        sensor_id = er.async_get(hass).async_get_entity_id(
            "sensor", DOMAIN, f"{AUTH['uid']}_101_{key}"
        )
        value = hass.states.get(sensor_id).state
        if with_ride:
            assert float(value) == expected
        else:
            assert value == ("0" if key == "trip_count" else "unknown")


async def test_trips_use_rest_user_id_and_battery_uses_garage_id(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        http.get(
            REST_BASE + "/user/motorcycles/data",
            payload={
                "data": {
                    "garage": [{"id_user_garage": 101, "id_user": 77, "id_rideet_box": 9}],
                    "boxes_status": [
                        {
                            "id_rideet_box": 9,
                            "mode": "parked",
                            "last_contact_time_ms": 1792342800000,
                        }
                    ],
                }
            },
        )
        http.get(REST_BASE + "/trips/77", payload={"data": {"sessions": [], "trips": []}})
        http.get(
            REST_BASE + "/box/101/moto-battery-last?id_moto_batt_last=0",
            payload={"data": {"moto_batt_info": []}},
        )
        client = RideetClient(session, AUTH)
        vehicles = await client.async_vehicles()
        assert vehicles[0].user_id == "77"
        assert vehicles[0].tracker_status["mode"] == "parked"
        assert await client.async_trips(vehicles[0].user_id) == {"sessions": [], "trips": []}
        assert await client.async_battery(vehicles[0].id) == []


async def test_optional_forbidden_is_not_invalid_login_or_retried(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        http.get(REST_BASE + "/trips/77", status=403)
        with pytest.raises(ApiError) as caught:
            await RideetClient(session, AUTH).async_trips("77")
        assert caught.value.status == 403


async def test_optional_expired_token_still_renews(http):
    async with ClientSession() as session:
        http.post(REFRESH_URL, payload=TOKEN_REPLY)
        mock_api_auth(http)
        http.get(REST_BASE + "/trips/77", status=401)
        mock_api_auth(http)
        http.get(REST_BASE + "/trips/77", payload={"data": {"sessions": [], "trips": []}})
        assert await RideetClient(session, AUTH).async_trips("77") == {"sessions": [], "trips": []}
