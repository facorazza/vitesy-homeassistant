"""Binary sensors for a Vitesy device."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VitesyCoordinator
from .entity import VitesyEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VitesyCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([VitesyWifiConnected(coordinator)])


class VitesyWifiConnected(VitesyEntity, BinarySensorEntity):
    """Whether the device has joined a Wi-Fi network."""

    _attr_translation_key = "wifi_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: VitesyCoordinator) -> None:
        super().__init__(coordinator, "wifi_connected")

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.wifi_connected
