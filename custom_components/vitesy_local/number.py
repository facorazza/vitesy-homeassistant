"""Number entities for a Vitesy device."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, PERCENTAGE
from homeassistant.core import HomeAssistant, callback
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
    if coordinator.supports_writes:
        async_add_entities([VitesyInternalLeds(coordinator)])
        return
    if not coordinator.is_natede_r0:
        return

    # The firmware is read during the first poll. If that read timed out, add
    # the entity as soon as a later poll reports the verified version. The
    # listener stays registered until unload; coordinator unsubscribe is not
    # idempotent.
    added = False

    @callback
    def _async_add_when_verified() -> None:
        nonlocal added
        if added or not coordinator.supports_writes:
            return
        added = True
        async_add_entities([VitesyInternalLeds(coordinator)])

    entry.async_on_unload(coordinator.async_add_listener(_async_add_when_verified))


class VitesyInternalLeds(VitesyEntity, NumberEntity):
    """Brightness of the device's internal status LEDs."""

    _attr_translation_key = "internal_leds"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:led-outline"

    def __init__(self, coordinator: VitesyCoordinator) -> None:
        super().__init__(coordinator, "internal_leds_number")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.internal_leds

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_internal_leds(round(value))
