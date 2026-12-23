"""Status sensors (only when an API user is configured)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Rut240ConfigEntry
from .coordinator import (
    CONN_MOBILE,
    CONN_NONE,
    CONN_OTHER,
    CONN_WIFI,
    CONN_WIRED,
    RouterStatus,
)
from .entity import Rut240CoordinatorEntity


@dataclass(frozen=True, kw_only=True)
class Rut240SensorDescription(SensorEntityDescription):
    value_fn: Callable[[RouterStatus], Any]


SENSORS: tuple[Rut240SensorDescription, ...] = (
    Rut240SensorDescription(
        key="active_connection",
        device_class=SensorDeviceClass.ENUM,
        options=[CONN_WIRED, CONN_MOBILE, CONN_WIFI, CONN_OTHER, CONN_NONE],
        value_fn=lambda s: s.active_connection,
    ),
    Rut240SensorDescription(
        key="last_boot",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.last_boot,
    ),
    Rut240SensorDescription(
        key="wan_uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.wan_uptime,
    ),
    Rut240SensorDescription(
        key="mobile_uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.mobile_uptime,
    ),
    Rut240SensorDescription(
        key="mobile_data_today",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s: s.data_today,
    ),
    Rut240SensorDescription(
        key="mobile_data_month",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s: s.data_month,
    ),
    Rut240SensorDescription(
        key="signal_bars",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.signal_bars,
    ),
    Rut240SensorDescription(
        key="signal_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.signal_rssi,
    ),
    Rut240SensorDescription(
        key="signal_rsrp",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.signal_rsrp,
    ),
    Rut240SensorDescription(
        key="signal_rsrq",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.signal_rsrq,
    ),
    Rut240SensorDescription(
        key="signal_sinr",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.signal_sinr,
    ),
    Rut240SensorDescription(
        key="mobile_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.mobile_state,
    ),
    Rut240SensorDescription(
        key="mobile_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.mobile_type,
    ),
    Rut240SensorDescription(
        key="sim_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.sim_state,
    ),
    Rut240SensorDescription(
        key="wan_ip",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.wan_ip,
    ),
    Rut240SensorDescription(
        key="mobile_ip",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.mobile_ip,
    ),
    Rut240SensorDescription(
        key="cpu_load",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda s: s.cpu_percent,
    ),
    Rut240SensorDescription(
        key="flash_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.flash_percent,
    ),
    Rut240SensorDescription(
        key="ram_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda s: s.ram_percent,
    ),
    Rut240SensorDescription(
        key="load_1m",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.load_1m,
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
    async_add_entities(Rut240Sensor(entry, coordinator, d) for d in SENSORS)


class Rut240Sensor(Rut240CoordinatorEntity, SensorEntity):
    entity_description: Rut240SensorDescription

    def __init__(self, entry, coordinator, description: Rut240SensorDescription) -> None:
        super().__init__(entry, coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)
