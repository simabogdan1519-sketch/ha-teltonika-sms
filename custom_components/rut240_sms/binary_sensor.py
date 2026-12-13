"""Binary sensors: on backup (4G), wired WAN, mobile, digital inputs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .coordinator import CONN_MOBILE, RouterStatus
from .entity import Rut240CoordinatorEntity


@dataclass(frozen=True, kw_only=True)
class Rut240BinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[RouterStatus], bool | None]


BINARY: tuple[Rut240BinaryDescription, ...] = (
    Rut240BinaryDescription(
        key="on_backup",
        value_fn=lambda s: None
        if s.active_connection is None
        else s.active_connection == CONN_MOBILE,
    ),
    Rut240BinaryDescription(
        key="wan_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda s: s.wan_up,
    ),
    Rut240BinaryDescription(
        key="mobile_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda s: s.mobile_connected,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Rut240ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    if coordinator is None:
        return
    entities: list[BinarySensorEntity] = [
        Rut240Binary(entry, coordinator, d) for d in BINARY
    ]
    data = coordinator.data
    if data is not None:
        entities.extend(
            Rut240DigitalInput(entry, coordinator, io_id)
            for io_id, io in data.io.items()
            if io.get("direction") == "in"
        )
    async_add_entities(entities)


class Rut240Binary(Rut240CoordinatorEntity, BinarySensorEntity):
    entity_description: Rut240BinaryDescription

    def __init__(self, entry, coordinator, description) -> None:
        super().__init__(entry, coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)


class Rut240DigitalInput(Rut240CoordinatorEntity, BinarySensorEntity):
    def __init__(self, entry, coordinator, io_id: str) -> None:
        super().__init__(entry, coordinator, f"io_{io_id}")
        self._io_id = io_id
        self._attr_entity_registry_enabled_default = False  # only if wired
        self._attr_translation_key = "digital_input"
        self._attr_translation_placeholders = {"id": io_id}

    @property
    def is_on(self) -> bool | None:
        io = (self.coordinator.data.io if self.coordinator.data else {}).get(self._io_id)
        return None if io is None else io["on"]
