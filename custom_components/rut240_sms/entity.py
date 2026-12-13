"""Shared entity base."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .api import build_base_url
from .const import DOMAIN


class Rut240Entity(Entity):
    """All entities hang off one device per router."""

    _attr_has_entity_name = True

    def __init__(self, entry) -> None:
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Teltonika",
            model="RutOS SMS Gateway",
            configuration_url=build_base_url(entry.data[CONF_HOST]),
        )
