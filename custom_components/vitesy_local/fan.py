"""Fan entity for a Vitesy device."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MAX_FAN_SPEED
from .coordinator import VitesyCoordinator
from .entity import VitesyEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VitesyCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coordinator.supports_writes:
        async_add_entities([VitesyFan(coordinator)])
        return
    if not coordinator.is_natede_r0:
        return

    # The firmware is read during the first poll. If that read timed out, add
    # the fan as soon as a later poll reports the verified version. The
    # listener stays registered until unload; coordinator unsubscribe is not
    # idempotent.
    added = False

    @callback
    def _async_add_when_verified() -> None:
        nonlocal added
        if added or not coordinator.supports_writes:
            return
        added = True
        async_add_entities([VitesyFan(coordinator)])

    entry.async_on_unload(coordinator.async_add_listener(_async_add_when_verified))


class VitesyFan(VitesyEntity, FanEntity):
    """The device fan, exposed as a 0-100 percentage."""

    _attr_name = None
    _attr_supported_features = FanEntityFeature.SET_SPEED
    _attr_speed_count = MAX_FAN_SPEED

    def __init__(self, coordinator: VitesyCoordinator) -> None:
        super().__init__(coordinator, "fan")

    @property
    def percentage(self) -> int | None:
        return self.coordinator.data.fan_speed

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.fan_speed)

    async def async_set_percentage(self, percentage: int) -> None:
        await self.coordinator.async_set_fan_speed(percentage)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        await self.async_set_percentage(
            percentage if percentage is not None else MAX_FAN_SPEED
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_set_percentage(0)
