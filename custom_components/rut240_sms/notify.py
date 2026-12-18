"""Notify entity: notify.send_message sends to the default recipients.

Use the rut240_sms.send_sms action to send to specific numbers (target).
"""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .entity import Rut240Entity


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
