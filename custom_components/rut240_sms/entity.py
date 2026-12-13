"""Shared entity bases."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import build_base_url
from .const import DOMAIN


def device_info(entry) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Teltonika",
        model="RutOS SMS Gateway",
        configuration_url=build_base_url(entry.data[CONF_HOST]),
    )


class Rut240Entity(Entity):
    """All entities hang off one device per router."""

    _attr_has_entity_name = True

    def __init__(self, entry) -> None:
        self._entry = entry
        self._attr_device_info = device_info(entry)


class Rut240CoordinatorEntity(CoordinatorEntity):
    """Status entities (REST API)."""

    _attr_has_entity_name = True

    def __init__(self, entry, coordinator, key: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device_info(entry)
