"""Notify for Teltonika RUT SMS.

* notify.NAME  (legacy service, supports `target:` with phone numbers)
* notify.send_message on the "SMS" entity (sends to the default recipients)
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.notify import (
    ATTR_TARGET,
    ATTR_TITLE,
    BaseNotificationService,
    NotifyEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import Rut240ConfigEntry
from .const import ATTR_ENTRY_ID, DOMAIN
from .entity import Rut240Entity


async def async_get_service(
    hass: HomeAssistant,
    config: ConfigType,
    discovery_info: DiscoveryInfoType | None = None,
) -> BaseNotificationService | None:
    """Legacy notify service, only created through discovery from a config entry."""
    if discovery_info is None:
        return None
    entry = hass.config_entries.async_get_entry(discovery_info[ATTR_ENTRY_ID])
    if entry is None or entry.domain != DOMAIN:
        return None
    service = Rut240NotificationService(entry)
    hass.data.setdefault(f"{DOMAIN}_legacy_services", {})[entry.entry_id] = service
    return service


class Rut240NotificationService(BaseNotificationService):
    """notify.NAME with targets = phone numbers."""

    def __init__(self, entry: Rut240ConfigEntry) -> None:
        self._entry = entry

    async def async_send_message(self, message: str = "", **kwargs: Any) -> None:
        await self._entry.runtime_data.async_send(
            message, kwargs.get(ATTR_TARGET), kwargs.get(ATTR_TITLE)
        )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Rut240ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entity for notify.send_message."""
    async_add_entities([Rut240NotifyEntity(entry)])


class Rut240NotifyEntity(Rut240Entity, NotifyEntity):
    """Sends to the default recipients from the options."""

    _attr_translation_key = "sms"

    def __init__(self, entry: Rut240ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_notify"

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        await self._entry.runtime_data.async_send(message, None, title)
