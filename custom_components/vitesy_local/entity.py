"""Shared entity base for the Vitesy Local integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import VitesyCoordinator


class VitesyEntity(CoordinatorEntity[VitesyCoordinator]):
    """An entity tied to the coordinator's single device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: VitesyCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        sw_version = (
            coordinator.data.firmware
            if coordinator.data is not None and coordinator.data.firmware
            else None
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            name=coordinator.device_name,
            manufacturer=MANUFACTURER,
            model=coordinator.model,
            sw_version=sw_version,
        )
