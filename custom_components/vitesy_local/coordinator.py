"""Polling coordinator for a Vitesy device."""

from __future__ import annotations

import logging
from datetime import timedelta

from bleak.exc import BleakError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import VitesyBleClient, VitesyData
from .const import (
    CONF_ADDRESS,
    CONF_FAMILY,
    CONF_REVISION,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_TYPE_NAMES,
    FAMILY_NATEDE,
    REVISION_R0,
    VERIFIED_WRITE_FIRMWARE,
)
from .protocol import ProtocolError

_LOGGER = logging.getLogger(__name__)


class VitesyCoordinator(DataUpdateCoordinator[VitesyData]):
    """Keep one BLE session open and poll it on an interval."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.address: str = entry.data[CONF_ADDRESS]
        self.family: str = entry.data[CONF_FAMILY]
        self.revision: str = entry.data[CONF_REVISION]
        self.model = DEVICE_TYPE_NAMES.get(
            (self.family, self.revision), "Vitesy device"
        )
        self.device_name = entry.data.get(CONF_NAME) or self.model
        self.client = VitesyBleClient(hass, self.address)

        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=self.device_name,
            update_interval=timedelta(seconds=interval),
        )

    @property
    def device_type(self) -> tuple[str, str]:
        return (self.family, self.revision)

    @property
    def is_natede_r0(self) -> bool:
        return self.device_type == (FAMILY_NATEDE, REVISION_R0)

    @property
    def supports_writes(self) -> bool:
        """Whether this device is a verified target for the writable entities."""
        return (
            self.is_natede_r0
            and self.data is not None
            and self.data.firmware == VERIFIED_WRITE_FIRMWARE
        )

    async def _async_update_data(self) -> VitesyData:
        try:
            return await self.client.read_all(self.device_type)
        except ProtocolError as err:
            raise UpdateFailed(str(err)) from err
        except (BleakError, TimeoutError) as err:
            raise UpdateFailed(f"Bluetooth error: {err}") from err

    async def async_set_fan_speed(self, speed: int) -> None:
        await self.client.set_fan_speed(speed)
        if self.data is not None:
            self.data.fan_speed = speed
            self.async_set_updated_data(self.data)

    async def async_set_internal_leds(self, percentage: int) -> None:
        await self.client.set_internal_leds(percentage)
        if self.data is not None:
            self.data.internal_leds = percentage
            self.async_set_updated_data(self.data)

    async def async_shutdown(self) -> None:
        await self.client.disconnect()
        await super().async_shutdown()
