"""Exercise HA's actual config-flow manager and forms."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.rideet.api import (
    CannotConnect,
    InvalidAuth,
    InvalidCode,
    RateLimited,
    RideetError,
    UnsupportedMFA,
)
from custom_components.rideet.const import CONF_AUTH, DOMAIN

from .conftest import AUTH

LOGIN = {"email": "rider@example.invalid", "password": "do-not-store-this"}


async def test_login_and_no_password_storage(hass, mock_client):
    with patch("custom_components.rideet.async_setup_entry", return_value=True):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        assert flow["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"email": LOGIN["email"], CONF_AUTH: AUTH}
    assert LOGIN["password"] not in str(result["data"])


@pytest.mark.parametrize(
    ("exception", "error"),
    [
        (InvalidAuth(), "invalid_auth"),
        (CannotConnect(), "cannot_connect"),
        (RateLimited(), "rate_limited"),
        (RideetError(), "api_error"),
        (UnsupportedMFA(), "unsupported_mfa"),
    ],
)
async def test_login_failures(hass, mock_client, exception, error):
    mock_client.async_login.side_effect = exception
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_email_verification(hass, mock_client):
    mock_client.async_login.return_value = True
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    assert result["step_id"] == "verification"
    assert not hass.config_entries.async_entries(DOMAIN)
    mock_client.async_verify_code.side_effect = InvalidCode()
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "123456"})
    assert result["errors"] == {"base": "invalid_code"}
    mock_client.async_verify_code.side_effect = None
    with patch("custom_components.rideet.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "654321"})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_AUTH] == AUTH


async def test_duplicate_account(hass, mock_client):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=AUTH["uid"], data={"email": LOGIN["email"], CONF_AUTH: AUTH}
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_existing_entry(hass, mock_client):
    old_auth = {**AUTH, "refresh_token": "revoked-refresh"}
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=AUTH["uid"], data={"email": LOGIN["email"], CONF_AUTH: old_auth}
    )
    entry.add_to_hass(hass)
    with (
        patch("custom_components.rideet.async_setup_entry", return_value=True),
        patch.object(hass.config_entries, "async_reload", return_value=True),
    ):
        flow = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id}, data=entry.data
        )
        assert flow["step_id"] == "reauth_confirm"
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_AUTH] == AUTH
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_reauth_rejects_another_account(hass, mock_client):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="different-account",
        data={"email": LOGIN["email"], CONF_AUTH: AUTH},
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id}, data=entry.data
    )
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
