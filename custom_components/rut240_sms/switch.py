"""Digital output(s) of the router."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .api import Rut240Error
from .const import DOMAIN
from .entity import Rut240CoordinatorEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Rut240ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    if coordinator is None or coordinator.data is None:
        return
    async_add_entities(
        Rut240Output(entry, coordinator, io_id)
        for io_id, io in coordinator.data.io.items()
        if io.get("direction") == "out"
    )


class Rut240Output(Rut240CoordinatorEntity, SwitchEntity):
    def __init__(self, entry, coordinator, io_id: str) -> None:
        super().__init__(entry, coordinator, f"io_{io_id}")
        self._io_id = io_id
        # only if something is wired; needs write access to services/io/general
        self._attr_entity_registry_enabled_default = False
        self._attr_translation_key = "digital_output"
        self._attr_translation_placeholders = {"id": io_id}

    @property
    def is_on(self) -> bool | None:
        io = (self.coordinator.data.io if self.coordinator.data else {}).get(self._io_id)
        return None if io is None else io["on"]

    async def _set(self, on: bool) -> None:
        try:
            await self.coordinator.client.async_set_output(self._io_id, on)
        except Rut240Error as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="io_failed",
                translation_placeholders={"id": self._io_id, "error": str(err)},
            ) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
