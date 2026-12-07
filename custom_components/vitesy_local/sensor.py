"""Sensor entities for a Vitesy device."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from .client import VitesyData
from .const import DOMAIN, FAMILY_SHELFY
from .coordinator import VitesyCoordinator
from .entity import VitesyEntity
from .protocol import SYSTEM_STATE_NAMES


def _sensor(data: VitesyData, field: str) -> StateType:
    if data.sensors is None:
        return None
    return data.sensors.get(field)


@dataclass(frozen=True, kw_only=True)
class VitesySensorDescription(SensorEntityDescription):
    """A sensor description with a value getter."""

    value_fn: Callable[[VitesyData], StateType]


SENSORS: tuple[VitesySensorDescription, ...] = (
    VitesySensorDescription(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: _sensor(data, "temperature"),
    ),
    VitesySensorDescription(
        key="humidity",
        translation_key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: _sensor(data, "humidity"),
    ),
    VitesySensorDescription(
        key="co2",
        translation_key="co2",
        device_class=SensorDeviceClass.CO2,
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: _sensor(data, "co2"),
    ),
    VitesySensorDescription(
        key="co",
        translation_key="co",
        device_class=SensorDeviceClass.CO,
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: _sensor(data, "co"),
    ),
    VitesySensorDescription(
        key="voc",
        translation_key="voc",
        device_class=SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: _sensor(data, "voc"),
    ),
    VitesySensorDescription(
        key="dust",
        translation_key="dust",
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:blur",
        value_fn=lambda data: _sensor(data, "dust"),
    ),
    VitesySensorDescription(
        key="fan_speed",
        translation_key="fan_speed",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:fan",
        value_fn=lambda data: data.fan_speed,
    ),
    VitesySensorDescription(
        key="internal_leds",
        translation_key="internal_leds",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:led-outline",
        value_fn=lambda data: data.internal_leds,
    ),
    VitesySensorDescription(
        key="system_state",
        translation_key="system_state",
        device_class=SensorDeviceClass.ENUM,
        options=list(SYSTEM_STATE_NAMES.values()),
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:state-machine",
        value_fn=lambda data: data.system_state,
    ),
    VitesySensorDescription(
        key="wifi_ssid",
        translation_key="wifi_ssid",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:wifi",
        value_fn=lambda data: data.wifi_ssid,
    ),
    VitesySensorDescription(
        key="wifi_rssi",
        translation_key="wifi_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.wifi_rssi,
    ),
    VitesySensorDescription(
        key="wifi_bssid",
        translation_key="wifi_bssid",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:access-point",
        value_fn=lambda data: data.wifi_bssid,
    ),
    VitesySensorDescription(
        key="firmware",
        translation_key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:chip",
        value_fn=lambda data: data.firmware,
    ),
    VitesySensorDescription(
        key="bootloader",
        translation_key="bootloader",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:chip",
        value_fn=lambda data: data.bootloader,
    ),
    VitesySensorDescription(
        key="platform_id",
        translation_key="platform_id",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:identifier",
        value_fn=lambda data: data.platform_id,
    ),
    VitesySensorDescription(
        key="battery_percent",
        translation_key="battery_percent",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.battery_percent,
    ),
)


def _supported(
    description: VitesySensorDescription, coordinator: VitesyCoordinator
) -> bool:
    if description.key == "battery_percent":
        return coordinator.family == FAMILY_SHELFY
    if description.key == "platform_id":
        return not coordinator.is_natede_r0
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VitesyCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        VitesySensor(coordinator, description)
        for description in SENSORS
        if _supported(description, coordinator)
    )


class VitesySensor(VitesyEntity, SensorEntity):
    """A decoded sensor or diagnostic value."""

    entity_description: VitesySensorDescription

    def __init__(
        self,
        coordinator: VitesyCoordinator,
        description: VitesySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value_fn(self.coordinator.data)
