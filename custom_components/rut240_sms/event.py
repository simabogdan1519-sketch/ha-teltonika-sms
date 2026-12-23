"""Event entity: fires on every accepted incoming SMS."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .const import ATTR_COMMAND, ATTR_FROM, ATTR_FROM_NAME, ATTR_TEXT, SIGNAL_SMS_RECEIVED
from .entity import Rut240Entity

EVENT_TYPE_RECEIVED = "received"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Rut240ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Rut240SmsEvent(entry)])


class Rut240SmsEvent(Rut240Entity, EventEntity):
    """Last received SMS (attributes: from, from_name, text, command)."""

    _attr_translation_key = "sms_received"
    _attr_event_types = [EVENT_TYPE_RECEIVED]

    def __init__(self, entry: Rut240ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_sms_received"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_SMS_RECEIVED.format(entry_id=self._entry.entry_id),
                self._handle,
            )
        )

    @callback
    def _handle(self, data: dict[str, Any]) -> None:
        self._trigger_event(
            EVENT_TYPE_RECEIVED,
            {k: data.get(k) for k in (ATTR_FROM, ATTR_FROM_NAME, ATTR_TEXT, ATTR_COMMAND)},
        )
        self.async_write_ha_state()
