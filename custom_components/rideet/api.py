"""Asynchronous client for the private Rideet API.

Passwords are used only for initial Firebase login. The persisted credentials
are the account UID, public client key, and renewable Firebase refresh token.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlencode

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import FUNCTION_BASE, PUBLIC_CONFIG, REST_BASE, VERSION
from .models import Vehicle, decode_firestore, timestamp


class RideetError(Exception):
    """A sanitized error, without credentials, URLs, or server response bodies."""


class CannotConnect(RideetError):
    """The service is temporarily unreachable."""


class InvalidAuth(RideetError):
    """The account needs to authenticate again."""


class InvalidCode(RideetError):
    """The verification code was rejected."""


class UnsupportedMFA(RideetError):
    """Firebase-level MFA is separate from Rideet email verification."""


class RateLimited(RideetError):
    """The provider requested that we wait."""

    def __init__(self, retry_after: int = 300) -> None:
        super().__init__("Rideet rate limit reached")
        self.retry_after = max(60, min(retry_after, 86400))


class ApiError(RideetError):
    """An HTTP error containing only a status and a known-format error code."""

    def __init__(self, status: int, code: str = "REQUEST_FAILED") -> None:
        self.status = status
        self.code = code
        super().__init__(f"Rideet request failed (HTTP {status}, {code})")


def _object(value: Any) -> dict:
    if not isinstance(value, dict):
        raise RideetError("Rideet returned an unexpected response format")
    return value


def _text(value: dict, key: str) -> str:
    result = value.get(key)
    if not isinstance(result, str) or not result:
        raise RideetError("Rideet returned incomplete authentication data")
    return result


def _error_code(payload: Any) -> str:
    if isinstance(payload, dict):
        error = payload.get("error")
        message = error.get("message", "") if isinstance(error, dict) else error
        if isinstance(message, str):
            match = re.match(r"^([A-Z][A-Z0-9_]{2,79})(?:$|\s|:)", message)
            if match:
                return match.group(1)
    return "REQUEST_FAILED"


class RideetClient:
    """Access only the logged-in user's garage and cached GPS positions."""

    def __init__(self, session: ClientSession, auth: dict | None = None) -> None:
        self.session = session
        self.auth = dict(auth or {})
        self.on_auth_update: Callable[[dict], None] | None = None
        self._id_token: str | None = None
        self._firebase_expiry = 0.0
        self._rideet_token: str | None = None
        self._rideet_expiry = 0.0
        self._verified = bool(auth)

    @property
    def uid(self) -> str:
        return _text(self.auth, "uid")

    def export_auth(self) -> dict[str, str]:
        """Never persist passwords, the secondary API password, or access tokens."""
        if not self._verified:
            raise InvalidAuth("Account verification is incomplete")
        return {key: _text(self.auth, key) for key in ("uid", "api_key", "refresh_token")}

    async def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict | None = None,
        headers: dict | None = None,
        form: bool = False,
        allow_text: bool = False,
    ) -> dict:
        """Use HA's shared session; refuse redirects carrying authentication."""
        kwargs: dict[str, Any] = {
            "headers": {
                "Accept": "application/json",
                "User-Agent": f"rideet-ha/{VERSION}",
                **(headers or {}),
            },
            "timeout": ClientTimeout(total=40),
            "allow_redirects": False,
        }
        if data is not None:
            kwargs["data" if form else "json"] = data
        try:
            async with self.session.request(method, url, **kwargs) as response:
                raw = await response.read()
                try:
                    payload = json.loads(raw) if raw else {}
                except ValueError, UnicodeError:
                    payload = None
                if response.status == 429:
                    retry = response.headers.get("Retry-After", "300")
                    raise RateLimited(int(retry) if retry.isdigit() else 300)
                if response.status >= 500:
                    raise CannotConnect("Rideet is temporarily unavailable")
                if response.status >= 300:
                    raise ApiError(response.status, _error_code(payload))
                if payload is None and allow_text:
                    return {}
                return _object(payload)
        except ClientError, TimeoutError, OSError:
            raise CannotConnect("Unable to connect to Rideet") from None

    async def async_login(self, email: str, password: str) -> bool:
        """Authenticate; return True when a Rideet email code is required."""
        config = await self._request("GET", PUBLIC_CONFIG)
        if config.get("projectId") != "rideetapp":
            raise RideetError("Unexpected Firebase project; credentials were not sent")
        key = _text(config, "apiKey")
        try:
            result = await self._request(
                "POST",
                "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?"
                + urlencode({"key": key}),
                data={"email": email, "password": password, "returnSecureToken": True},
            )
        except ApiError as err:
            if err.status in (400, 401, 403) and err.code in {
                "INVALID_LOGIN_CREDENTIALS",
                "INVALID_PASSWORD",
                "EMAIL_NOT_FOUND",
                "INVALID_EMAIL",
                "USER_DISABLED",
                "OPERATION_NOT_ALLOWED",
            }:
                raise InvalidAuth("Email/password login was rejected") from None
            if err.code == "TOO_MANY_ATTEMPTS_TRY_LATER":
                raise RateLimited() from None
            raise
        if result.get("mfaPendingCredential"):
            raise UnsupportedMFA("Firebase MFA is not yet supported")
        self.auth = {
            "uid": _text(result, "localId"),
            "api_key": key,
            "refresh_token": _text(result, "refreshToken"),
        }
        self._id_token = _text(result, "idToken")
        self._firebase_expiry = time.time() + int(result.get("expiresIn", 3600))
        self._verified = False
        profile = await self._firestore("")
        settings = profile.get("twoFA", {})
        if not isinstance(settings, dict) or not isinstance(settings.get("enabled", False), bool):
            raise RideetError("Unexpected Rideet verification settings")
        if settings.get("enabled", False):
            await self._request(
                "POST",
                FUNCTION_BASE + "/onSignInSuccess",
                data=self._device(),
                headers={"Authorization": "Bearer " + self._id_token},
                allow_text=True,
            )
            return True
        await self._finish_login()
        return False

    def _device(self) -> dict:
        return {
            "uid": self.uid,
            "deviceManufacturer": "Home Assistant",
            "deviceModel": "Rideet integration",
        }

    async def async_verify_code(self, code: str) -> None:
        """Complete the app's own email-verification flow."""
        if not re.fullmatch(r"\d{4,10}", code):
            raise InvalidCode("Invalid verification-code format")
        try:
            await self._request(
                "POST",
                FUNCTION_BASE + "/verify2FACode",
                data={**self._device(), "code": code},
                headers={"Authorization": "Bearer " + await self._firebase_token()},
                allow_text=True,
            )
        except ApiError as err:
            if err.status in (400, 401, 403):
                raise InvalidCode("Verification code was rejected") from None
            raise
        self._firebase_expiry = 0
        await self._firebase_token()
        await self._finish_login()

    async def _finish_login(self) -> None:
        self._verified = True
        await self._api_token(force=True)

    async def _firebase_token(self) -> str:
        if self._firebase_expiry <= time.time() + 120:
            try:
                result = await self._request(
                    "POST",
                    "https://securetoken.googleapis.com/v1/token?"
                    + urlencode({"key": _text(self.auth, "api_key")}),
                    form=True,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": _text(self.auth, "refresh_token"),
                    },
                )
            except ApiError as err:
                if err.status in (400, 401, 403):
                    raise InvalidAuth("Login session expired; sign in again") from None
                raise
            if result.get("user_id", self.uid) != self.uid:
                raise InvalidAuth("Token refresh returned a different account")
            self._id_token = _text(result, "id_token")
            self.auth["refresh_token"] = _text(result, "refresh_token")
            self._firebase_expiry = time.time() + int(result.get("expires_in", 3600))
            # Save rotated tokens immediately, even if a later API request fails.
            if self._verified and self.on_auth_update:
                self.on_auth_update(self.export_auth())
        if not self._id_token:
            raise InvalidAuth("No active Firebase session")
        return self._id_token

    async def _firestore(self, suffix: str) -> dict:
        token = await self._firebase_token()
        uid = quote(self.uid, safe="")
        try:
            result = await self._request(
                "GET",
                f"https://firestore.googleapis.com/v1/projects/rideetapp/databases/(default)/documents/users/{uid}{suffix}",
                headers={"Authorization": "Bearer " + token},
            )
        except ApiError as err:
            if err.status in (401, 403):
                raise InvalidAuth("Rideet account access was rejected") from None
            raise
        try:
            return {
                key: decode_firestore(value) for key, value in _object(result.get("fields")).items()
            }
        except TypeError, ValueError, KeyError:
            raise RideetError("Unexpected Rideet account document format") from None

    async def _api_token(self, force: bool = False) -> str:
        if not self._verified:
            raise InvalidAuth("Complete account verification first")
        if force or self._rideet_expiry <= time.time() + 120:
            credentials = await self._firestore("/private/api")
            try:
                result = await self._request(
                    "POST",
                    REST_BASE + "/auth/signin",
                    data={
                        "email": _text(credentials, "email"),
                        "password": _text(credentials, "password"),
                    },
                )
            except ApiError as err:
                if err.status in (400, 401, 403):
                    raise InvalidAuth("Rideet API login was rejected") from None
                raise
            self._rideet_token = _text(result, "token")
            expiry = timestamp(result.get("exp"))
            self._rideet_expiry = (
                datetime.fromisoformat(expiry).timestamp() if expiry else time.time() + 1800
            )
        if not self._rideet_token:
            raise InvalidAuth("No active Rideet session")
        return self._rideet_token

    async def _get(self, path: str, *, optional: bool = False) -> dict:
        for attempt in range(2):
            token = await self._api_token(force=attempt == 1)
            try:
                return await self._request(
                    "GET",
                    REST_BASE + path,
                    headers={
                        "x-access-token": token,
                        "fcm-token": "",
                        "Content-Type": "application/json",
                    },
                )
            except ApiError as err:
                if optional and err.status == 403:
                    raise
                if err.status not in (401, 403):
                    raise
                if attempt:
                    raise InvalidAuth("Rideet API session was rejected") from None
        raise InvalidAuth("Rideet authentication failed")

    async def async_vehicles(self) -> list[Vehicle]:
        data = await self.async_garage_data()
        rows = data.get("garage")
        if not isinstance(rows, list):
            raise RideetError("Rideet returned an unexpected garage format")
        status_rows = data.get("boxes_status")
        statuses = {
            str(row.get("id_rideet_box")): row
            for row in (status_rows if isinstance(status_rows, list) else [])
            if isinstance(row, dict)
        }
        vehicles: dict[str, Vehicle] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            identifier = str(row.get("id_user_garage", ""))
            tracker = row.get("id_rideet_box")
            if (
                not identifier.isascii()
                or not identifier.isdigit()
                or tracker in (None, "", 0, "0", False)
            ):
                continue
            name = str(row.get("name") or row.get("model") or f"Bike {identifier}")[:80]
            user_id = str(row.get("id_user", ""))
            user_id = user_id if user_id.isascii() and user_id.isdigit() else None
            status = statuses.get(str(tracker), {})
            vehicles[identifier] = Vehicle(
                identifier,
                name,
                user_id,
                {
                    key: status[key]
                    for key in ("active", "mode", "last_contact_time_ms")
                    if key in status
                },
            )
        return list(vehicles.values())

    async def async_positions(self, vehicle_id: str, cursor: int) -> list:
        if not vehicle_id.isascii() or not vehicle_id.isdigit() or cursor < 0:
            raise RideetError("Invalid vehicle identifier or cursor")
        result = await self._get(f"/security/{vehicle_id}/position-info/{cursor}")
        rows = _object(result.get("data", result)).get("position_info")
        if not isinstance(rows, list):
            raise RideetError("Rideet returned an unexpected GPS format")
        return rows

    async def async_trips(self, user_id: str) -> dict:
        """Read the authenticated account's cloud trip/session snapshot."""
        if not user_id.isascii() or not user_id.isdigit():
            raise RideetError("Invalid Rideet user identifier")
        result = await self._get(f"/trips/{user_id}", optional=True)
        data = _object(result.get("data", result))
        if not isinstance(data.get("sessions"), list) or not isinstance(data.get("trips"), list):
            raise RideetError("Rideet returned an unexpected trip format")
        return data

    async def async_battery(self, vehicle_id: str) -> list:
        """Read stored motorcycle voltage; never request a tracker update."""
        if not vehicle_id.isascii() or not vehicle_id.isdigit():
            raise RideetError("Invalid Rideet vehicle identifier")
        result = await self._get(
            f"/box/{vehicle_id}/moto-battery-last?id_moto_batt_last=0", optional=True
        )
        rows = _object(result.get("data", result)).get("moto_batt_info")
        if not isinstance(rows, list):
            raise RideetError("Rideet returned an unexpected battery format")
        return rows

    async def async_document(self, path: str, params: dict | None = None) -> dict:
        """Read a document or collection scoped to the signed-in user."""
        root = "https://firestore.googleapis.com/v1/projects/rideetapp/databases/(default)/documents/users/"
        url = root + quote(self.uid, safe="") + "/" + path
        if params:
            url += "?" + urlencode(params, doseq=True)
        return await self._request(
            "GET", url, headers={"Authorization": "Bearer " + await self._firebase_token()}
        )

    async def async_commit(self, writes: list[dict]) -> None:
        """Apply one version-guarded changeset. Never retry a failed write."""
        reply = await self._request(
            "POST",
            "https://firestore.googleapis.com/v1/projects/rideetapp/databases/(default)/documents:commit",
            headers={"Authorization": "Bearer " + await self._firebase_token()},
            data={"writes": writes},
        )
        if not reply.get("commitTime") or len(reply.get("writeResults", [])) != len(writes):
            raise RideetError("Unconfirmed commit")

    async def async_garage_data(self) -> dict:
        result = await self._get("/user/motorcycles/data")
        return _object(result.get("data", result))

    async def async_correct_km(self, vehicle_id: str, km: int, now_ms: int) -> None:
        """Submit an absolute Rideet reading only. Never send hardware commands."""
        result = await self._request(
            "PUT",
            REST_BASE + "/garage/review-km",
            headers={
                "x-access-token": await self._api_token(),
                "fcm-token": "",
                "Content-Type": "application/json",
            },
            data={"id_user_moto": int(vehicle_id), "km": km, "unix_time_ms": now_ms},
        )
        if "km_meas_at_review" not in _object(result.get("data", result)):
            raise RideetError("Unconfirmed correction")
