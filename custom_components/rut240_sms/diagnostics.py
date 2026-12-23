"""Diagnostics (Settings > Devices > ... > Download diagnostics)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import Rut240ConfigEntry
from .const import (
    CONF_ALLOWED_SENDERS,
    CONF_API_PASSWORD,
    CONF_API_USERNAME,
    CONF_DEFAULT_RECIPIENTS,
    CONF_WEBHOOK_ID,
)

TO_REDACT = {
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_API_PASSWORD,
    CONF_API_USERNAME,
    CONF_WEBHOOK_ID,
    CONF_DEFAULT_RECIPIENTS,
    CONF_ALLOWED_SENDERS,
    "wan_ip",
    "mobile_ip",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: Rut240ConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data.coordinator
    status: dict[str, Any] | None = None
    if coordinator is not None and coordinator.data is not None:
        status = asdict(coordinator.data)
        if status.get("last_boot") is not None:
            status["last_boot"] = status["last_boot"].isoformat()
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "status_enabled": coordinator is not None,
        "last_update_success": coordinator.last_update_success if coordinator else None,
        "status": async_redact_data(status, TO_REDACT) if status else None,
        "modem_status_fields": coordinator.modem_keys if coordinator else None,
    }
