"""Home Assistant UI login, email verification, reauthentication and options."""

from __future__ import annotations

import math
from typing import Any

import probatio as vol
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    CannotConnect,
    InvalidAuth,
    InvalidCode,
    RateLimited,
    RideetClient,
    RideetError,
    UnsupportedMFA,
)
from .const import (
    CONF_AUTH,
    CONF_BATTERY_GREEN_FROM,
    CONF_BATTERY_RED_BELOW,
    CONF_HISTORY_DAYS,
    CONF_POLL_INTERVAL,
    DEFAULT_BATTERY_GREEN_FROM,
    DEFAULT_BATTERY_RED_BELOW,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
)


class RideetConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Rideet account without storing its password."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: RideetClient | None = None
        self._email = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> RideetOptionsFlow:
        return RideetOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._login_step("user", user_input)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._email = entry_data.get(CONF_EMAIL, "")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._login_step("reauth_confirm", user_input)

    async def _login_step(self, step_id: str, user_input: dict | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip()
            # The password stays in this call, never in entry data or client state.
            self._client = RideetClient(async_get_clientsession(self.hass))
            try:
                needs_code = await self._client.async_login(self._email, user_input[CONF_PASSWORD])
                if needs_code:
                    return await self.async_step_verification()
                return await self._finish()
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except UnsupportedMFA:
                errors["base"] = "unsupported_mfa"
            except RateLimited:
                errors["base"] = "rate_limited"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except RideetError:
                errors["base"] = "api_error"
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL, default=self._email): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)
                    ),
                    vol.Required(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_verification(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if self._client is None:
            return self.async_abort(reason="verification_expired")
        if user_input is not None:
            try:
                await self._client.async_verify_code(user_input["code"].strip())
                return await self._finish()
            except InvalidCode:
                errors["base"] = "invalid_code"
            except InvalidAuth:
                return self.async_abort(reason="verification_expired")
            except RateLimited:
                errors["base"] = "rate_limited"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except RideetError:
                errors["base"] = "api_error"
        return self.async_show_form(
            step_id="verification",
            data_schema=vol.Schema({vol.Required("code"): selector.TextSelector()}),
            errors=errors,
        )

    async def _finish(self) -> ConfigFlowResult:
        assert self._client is not None
        # A valid login is also useful for accounts whose tracker is installed later.
        # Empty garages are allowed; tracked vehicles are discovered on every poll.
        await self._client.async_vehicles()
        await self.async_set_unique_id(self._client.uid)
        data = {CONF_EMAIL: self._email, CONF_AUTH: self._client.export_auth()}
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch()
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data_updates=data)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=f"Rideet ({self._email})", data=data)


class RideetOptionsFlow(OptionsFlow):
    """Adjust cloud polling without asking for a password again."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if (
                not math.isfinite(user_input[CONF_BATTERY_GREEN_FROM])
                or not math.isfinite(user_input[CONF_BATTERY_RED_BELOW])
                or user_input[CONF_BATTERY_GREEN_FROM] <= user_input[CONF_BATTERY_RED_BELOW]
            ):
                errors["base"] = "invalid_battery_thresholds"
            else:
                return self.async_create_entry(title="", data=user_input)
        values = user_input if user_input is not None else self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_POLL_INTERVAL,
                        default=values.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                    ): vol.All(
                        vol.Coerce(int), vol.Range(min=MIN_POLL_INTERVAL, max=MAX_POLL_INTERVAL)
                    ),
                    vol.Required(
                        CONF_HISTORY_DAYS,
                        default=values.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=90)),
                    vol.Required(
                        CONF_BATTERY_RED_BELOW,
                        default=values.get(CONF_BATTERY_RED_BELOW, DEFAULT_BATTERY_RED_BELOW),
                    ): vol.All(vol.Coerce(float), vol.Range(min=1, max=24)),
                    vol.Required(
                        CONF_BATTERY_GREEN_FROM,
                        default=values.get(CONF_BATTERY_GREEN_FROM, DEFAULT_BATTERY_GREEN_FROM),
                    ): vol.All(vol.Coerce(float), vol.Range(min=1, max=24)),
                }
            ),
            errors=errors,
        )
