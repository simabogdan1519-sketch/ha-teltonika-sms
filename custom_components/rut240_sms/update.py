"""Firmware version / update available (information only)."""

from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .entity import Rut240CoordinatorEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Rut240ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    if coordinator is None:
        return
    async_add_entities([Rut240Firmware(entry, coordinator)])


class Rut240Firmware(Rut240CoordinatorEntity, UpdateEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry, coordinator) -> None:
        super().__init__(entry, coordinator, "firmware")

    @property
    def installed_version(self) -> str | None:
        return self.coordinator.data.firmware if self.coordinator.data else None

    @property
    def latest_version(self) -> str | None:
        return self.coordinator.data.firmware_latest if self.coordinator.data else None
