"""RutOS REST API client (read status, toggle digital output)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from .api import (
    Rut240AuthError,
    Rut240ConnectionError,
    Rut240Error,
    Rut240PermissionError,
    build_base_url,
)
from .const import DEFAULT_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class Rut240RestClient:
    """Token based client for https://<router>/api/..."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, username: str, password: str
    ) -> None:
        self._session = session
        self._base = f"{build_base_url(host)}/api"
        self._username = username
        self._password = password
        self._token: str | None = None
        self._lock = asyncio.Lock()

    async def _raw(
        self, method: str, path: str, json: Any = None, token: str | None = None
    ) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with asyncio.timeout(DEFAULT_TIMEOUT):
                async with self._session.request(
                    method, f"{self._base}{path}", json=json, headers=headers
                ) as resp:
                    try:
                        body = await resp.json(content_type=None)
                    except ValueError:
                        body = None
                    return resp.status, body
        except (aiohttp.ClientError, TimeoutError) as err:
            raise Rut240ConnectionError(str(err) or type(err).__name__) from err

    async def async_login(self) -> None:
        """Get a fresh session token."""
        status, body = await self._raw(
            "POST", "/login", {"username": self._username, "password": self._password}
        )
        token = (body or {}).get("data", {}).get("token") if isinstance(body, dict) else None
        if status in (401, 403) or not token:
            raise Rut240AuthError
        self._token = token

    async def _request(self, method: str, path: str, json: Any = None) -> Any:
        async with self._lock:
            if self._token is None:
                await self.async_login()
            token = self._token
        status, body = await self._raw(method, path, json, token)
        if status == 401:  # token expired (≈5 min) -> login once and retry
            async with self._lock:
                await self.async_login()
                token = self._token
            status, body = await self._raw(method, path, json, token)
        if status == 401:
            raise Rut240AuthError
        if status == 403:
            raise Rut240PermissionError("the RutOS API user has no permission")
        if not isinstance(body, dict):
            raise Rut240Error(f"HTTP {status}: unexpected answer")
        return body

    async def async_get(self, path: str) -> Any:
        body = await self._request("GET", path)
        if not body.get("success"):
            raise Rut240Error(str(body.get("errors"))[:200])
        return body.get("data")

    async def async_bulk(self, paths: list[str]) -> dict[str, Any]:
        """GET several endpoints in one request. Failed ones map to None."""
        body = await self._request(
            "POST", "/bulk", {"data": [{"endpoint": p, "method": "GET"} for p in paths]}
        )
        out: dict[str, Any] = {}
        items = body.get("data") or []
        for path, item in zip(paths, items):
            if isinstance(item, dict) and item.get("success"):
                out[path] = item.get("data")
            else:
                out[path] = None
                _LOGGER.debug("%s failed: %s", path, item)
        return out

    async def async_set_output(self, io_id: str, on: bool) -> None:
        body = await self._request(
            "POST",
            f"/io/{io_id}/actions/change_state",
            {"data": {"value": "1" if on else "0"}},
        )
        if not body.get("success"):
            raise Rut240Error(str(body.get("errors"))[:200])

    async def async_modem_id(self) -> str:
        """Id of the built-in (or first) modem, e.g. '1-1'."""
        modems = await self.async_get("/modems/status_basic")
        if not isinstance(modems, list) or not modems:
            raise Rut240Error("no modem found")
        modem = next((m for m in modems if m.get("builtin") or m.get("primary")), modems[0])
        if not modem.get("id"):
            raise Rut240Error("no modem found")
        return str(modem["id"])

    async def async_exec_at(self, modem_id: str, command: str) -> str:
        """Run one AT command on the modem and return its answer."""
        body = await self._request(
            "POST", f"/modems/{modem_id}/actions/exec_at", {"data": {"command": command}}
        )
        if not body.get("success"):
            raise Rut240Error(str(body.get("errors"))[:200])
        data = body.get("data")
        return str(data.get("response", "") if isinstance(data, dict) else data or "")
