"""Async BLE transport for one Vitesy device.

The device serialises commands: one request is written, then the matching
notification resolves the pending future. Sensor notifications arrive
unsolicited every few seconds and are ignored unless a sensor read is pending.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional, TypeVar

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback

from .const import (
    Cmd,
    FAMILY_NATEDE,
    FAMILY_SHELFY,
    MAIN_CHARACTERISTIC_UUID,
    REQUEST_TIMEOUT,
    REVISION_R0,
)
from .protocol import (
    ProtocolError,
    command_of,
    decode_boolean,
    decode_checkup,
    decode_firmware_versions,
    decode_mac_address,
    decode_message,
    decode_sensors,
    decode_single_byte,
    decode_system_state,
    encode_request,
    fan_speed_frame,
    internal_leds_frame,
    parse_response,
    write_system_state,
)

_LOGGER = logging.getLogger(__name__)

_T = TypeVar("_T")


@dataclass
class VitesyData:
    """One poll of a device."""

    sensors: Optional[dict[str, float]] = None
    fan_speed: Optional[int] = None
    internal_leds: Optional[int] = None
    system_state: Optional[str] = None
    wifi_connected: Optional[bool] = None
    wifi_ssid: Optional[str] = None
    wifi_rssi: Optional[int] = None
    wifi_bssid: Optional[str] = None
    firmware: Optional[str] = None
    bootloader: Optional[str] = None
    platform_id: Optional[str] = None
    battery_percent: Optional[int] = None
    battery_voltage: Optional[int] = None
    checkup: Optional[dict[str, Any]] = None


class VitesyBleClient:
    """A reconnecting, command-serialising GATT client."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self._hass = hass
        self._address = address
        self._client: Optional[BleakClientWithServiceCache] = None
        self._lock = asyncio.Lock()
        self._pending: dict[int, asyncio.Future[bytes]] = {}
        self._firmware: Optional[tuple[str, str]] = None
        self._platform_id: Optional[str] = None

    # connection

    def _ble_device(self) -> BLEDevice:
        """Ask Home Assistant's Bluetooth stack for the best adapter route."""
        device = bluetooth.async_ble_device_from_address(
            self._hass, self._address, connectable=True
        )
        if device is None:
            raise BleakError(f"{self._address} is not in range")
        return device

    async def _ensure_connected(self) -> None:
        if self._client is not None and self._client.is_connected:
            return
        if self._client is not None:
            await self._drop_client()

        _LOGGER.debug("Connecting to %s", self._address)
        self._client = await establish_connection(
            BleakClientWithServiceCache,
            self._ble_device(),
            self._address,
            disconnected_callback=self._handle_disconnect,
            ble_device_callback=self._ble_device,
        )
        try:
            await self._client.start_notify(
                MAIN_CHARACTERISTIC_UUID, self._handle_notification
            )
        except BleakError:
            await self._drop_client()
            raise

    @callback
    def _handle_disconnect(self, _client: BleakClientWithServiceCache) -> None:
        _LOGGER.debug("Disconnected from %s", self._address)
        self._client = None
        self._fail_pending(ProtocolError("device disconnected"))

    def _fail_pending(self, error: Exception) -> None:
        pending = list(self._pending.values())
        self._pending.clear()
        for future in pending:
            if not future.done():
                future.set_exception(error)

    @callback
    def _handle_notification(self, _sender: Any, data: bytearray) -> None:
        packet = bytes(data)
        code = command_of(packet)
        if code is None:
            return
        future = self._pending.get(code)
        if future is not None and not future.done():
            future.set_result(packet)

    async def _drop_client(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:  # pragma: no cover - best effort
                _LOGGER.debug("Ignoring error while disconnecting", exc_info=True)

    async def disconnect(self) -> None:
        self._fail_pending(ProtocolError("client stopped"))
        await self._drop_client()

    # requests

    async def _exchange(self, frame: bytes, code: int) -> bytes:
        async with self._lock:
            await self._ensure_connected()
            assert self._client is not None

            future: asyncio.Future[bytes] = self._hass.loop.create_future()
            if code in self._pending:
                raise ProtocolError(f"command {code} is already pending")
            self._pending[code] = future
            try:
                await self._client.write_gatt_char(
                    MAIN_CHARACTERISTIC_UUID, frame, response=True
                )
                packet = await asyncio.wait_for(future, REQUEST_TIMEOUT)
            except asyncio.TimeoutError as err:
                raise ProtocolError(f"command {code} timed out") from err
            except BleakError:
                await self._drop_client()
                raise
            finally:
                self._pending.pop(code, None)

        return parse_response(packet)

    async def request(self, code: int, payload: bytes = b"") -> bytes:
        return await self._exchange(encode_request(code, payload), code)

    async def _optional(self, code: int, payload: bytes = b"") -> Optional[bytes]:
        try:
            return await self.request(code, payload)
        except ProtocolError as err:
            _LOGGER.debug("Optional command %s failed: %s", code, err)
            return None

    async def _read_value(
        self, code: int, decoder: Callable[[bytes], _T]
    ) -> Optional[_T]:
        payload = await self._optional(code)
        if payload is None:
            return None
        try:
            return decoder(payload)
        except ProtocolError as err:
            _LOGGER.debug("Could not decode command %s: %s", code, err)
            return None

    # writes

    async def set_fan_speed(self, speed: int) -> None:
        await self._exchange(fan_speed_frame(speed), Cmd.WRITE_FAN_SPEED)

    async def set_internal_leds(self, percentage: int) -> None:
        await self._exchange(internal_leds_frame(percentage), Cmd.WRITE_INTERNAL_LEDS)

    async def set_system_state(self, state: str) -> None:
        await self._exchange(write_system_state(state), Cmd.WRITE_SYSTEM_STATE)

    # polling

    async def read_all(self, device_type: tuple[str, str]) -> VitesyData:
        family, revision = device_type
        data = VitesyData()

        data.sensors = decode_sensors(await self.request(Cmd.SENSORS))

        data.fan_speed = await self._read_value(
            Cmd.READ_FAN_SPEED, lambda payload: decode_single_byte(payload, "fan speed")
        )
        data.internal_leds = await self._read_value(
            Cmd.READ_INTERNAL_LEDS,
            lambda payload: decode_single_byte(payload, "internal LEDs"),
        )
        data.system_state = await self._read_value(
            Cmd.READ_SYSTEM_STATE, decode_system_state
        )
        data.wifi_connected = await self._read_value(
            Cmd.READ_WIFI_CONNECTED,
            lambda payload: decode_boolean(payload, "Wi-Fi connected"),
        )

        data.wifi_ssid = await self._read_long(
            Cmd.READ_WIFI_SSID, Cmd.READ_WIFI_SSID_OVERFLOW
        )
        data.wifi_bssid = await self._read_bssid()

        await self._optional(Cmd.REFRESH_WIFI_RSSI)
        data.wifi_rssi = await self._read_value(
            Cmd.READ_WIFI_RSSI,
            lambda payload: decode_single_byte(payload, "Wi-Fi RSSI"),
        )

        if self._firmware is None:
            self._firmware = await self._read_firmware(device_type)
        if self._firmware is not None:
            data.firmware, data.bootloader = self._firmware

        if self._platform_id is None and (family, revision) != (
            FAMILY_NATEDE,
            REVISION_R0,
        ):
            payload = await self._optional(Cmd.READ_PLATFORM_ID)
            if payload is not None:
                self._platform_id = decode_message(payload).rstrip("\x00")
        data.platform_id = self._platform_id

        if family != FAMILY_NATEDE or revision != REVISION_R0:
            payload = await self._optional(Cmd.READ_CHECKUP)
            if payload is not None:
                try:
                    data.checkup = decode_checkup(payload)
                except ProtocolError as err:
                    _LOGGER.debug("Could not decode checkup: %s", err)

        if family == FAMILY_SHELFY:
            data.battery_percent = await self._read_value(
                Cmd.READ_BATTERY_PERCENT,
                lambda payload: decode_single_byte(payload, "battery percent"),
            )
            data.battery_voltage = await self._read_value(
                Cmd.READ_BATTERY_VOLTAGE,
                lambda payload: decode_single_byte(payload, "battery voltage"),
            )

        return data

    async def _read_firmware(
        self, device_type: tuple[str, str]
    ) -> Optional[tuple[str, str]]:
        family, revision = device_type
        payload = await self._optional(Cmd.READ_FIRMWARE_VERSION)
        if payload is None:
            return None
        single_string = family == FAMILY_SHELFY or (
            family == FAMILY_NATEDE and revision == REVISION_R0
        )
        if single_string:
            return decode_message(payload).rstrip("\x00"), ""
        try:
            versions = decode_firmware_versions(payload)
        except ProtocolError as err:
            _LOGGER.debug("Could not decode firmware versions: %s", err)
            return None
        return versions["firmware"], versions["bootloader"]

    async def _read_long(self, start: int, overflow: int) -> Optional[str]:
        first = await self._optional(start)
        if first is None:
            return None
        second = await self._optional(overflow)
        return decode_message(first).rstrip("\x00") + (
            decode_message(second).rstrip("\x00") if second else ""
        )

    async def _read_bssid(self) -> Optional[str]:
        payload = await self._optional(Cmd.READ_WIFI_BSSID)
        if payload is None:
            return None
        try:
            return decode_mac_address(payload)
        except ProtocolError as err:
            _LOGGER.debug("Could not decode BSSID: %s", err)
            return None
