"""Transport tests for the Home Assistant BLE client.

Home Assistant and bleak are replaced with small fakes so the request/response
engine, fan validation, and reconnect path can be tested without an adapter.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "custom_components/vitesy_local"


def _module(name: str, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


# -- fake bleak / Home Assistant -------------------------------------------


class BleakError(Exception):
    pass


class BLEDevice:
    pass


class FakeBleakClient:
    def __init__(self, responses: dict[int, bytes]) -> None:
        self.responses = responses
        self.writes: list[bytes] = []
        self.is_connected = True
        self._notify = None

    async def start_notify(self, _uuid: str, callback) -> None:
        self._notify = callback

    async def write_gatt_char(
        self, _uuid: str, frame: bytes, response: bool = True
    ) -> None:
        self.writes.append(bytes(frame))
        code = frame[0]
        payload = self.responses.get(code, b"")
        packet = bytes([0, len(payload) + 2, code, 0]) + payload
        asyncio.get_running_loop().call_soon(self._notify, self, bytearray(packet))

    async def disconnect(self) -> None:
        self.is_connected = False


class Connection:
    def __init__(self) -> None:
        self.client: FakeBleakClient | None = None
        self.device_available = True

    async def establish(self, _client_class, _device, _name, **_kwargs):
        assert self.client is not None
        return self.client

    def ble_device(self, _hass, address, connectable: bool = True):
        # Home Assistant looks up the address exactly, and adapters report it
        # in uppercase.
        if not self.device_available or address != address.upper():
            return None
        return BLEDevice()


connection = Connection()


def _install_fakes() -> None:
    bleak = _module("bleak")
    backends = _module("bleak.backends")
    device = _module("bleak.backends.device", BLEDevice=BLEDevice)
    exc = _module("bleak.exc", BleakError=BleakError)
    bleak.backends = backends  # type: ignore[attr-defined]
    backends.device = device  # type: ignore[attr-defined]
    bleak.exc = exc  # type: ignore[attr-defined]

    _module(
        "bleak_retry_connector",
        BleakClientWithServiceCache=FakeBleakClient,
        establish_connection=connection.establish,
    )

    homeassistant = _module("homeassistant")
    components = _module("homeassistant.components")
    bluetooth = _module(
        "homeassistant.components.bluetooth",
        async_ble_device_from_address=connection.ble_device,
    )
    components.bluetooth = bluetooth  # type: ignore[attr-defined]
    homeassistant.components = components  # type: ignore[attr-defined]
    _module(
        "homeassistant.core",
        HomeAssistant=object,
        callback=lambda func: func,
    )


_install_fakes()

# Load const/protocol/client under a private package so the integration's
# __init__.py (which needs more of Home Assistant) is not imported.
_PACKAGE = "vitesy_client_test"
_package = types.ModuleType(_PACKAGE)
_package.__path__ = [str(PACKAGE_DIR)]
sys.modules[_PACKAGE] = _package


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        f"{_PACKAGE}.{name}", PACKAGE_DIR / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


const = _load("const")
protocol = _load("protocol")
client = _load("client")

RESPONSES: dict[int, bytes] = {
    const.Cmd.SENSORS: bytes.fromhex("00a702e0000000000000010e"),
    const.Cmd.READ_FAN_SPEED: bytes([42]),
    const.Cmd.READ_INTERNAL_LEDS: bytes([7]),
    const.Cmd.READ_SYSTEM_STATE: bytes([4]),
    const.Cmd.READ_WIFI_CONNECTED: bytes([1]),
    const.Cmd.READ_WIFI_SSID: b"Casa",
    const.Cmd.READ_WIFI_SSID_OVERFLOW: b"",
    const.Cmd.READ_WIFI_BSSID: bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF]),
    const.Cmd.READ_WIFI_RSSI: bytes([176]),
    const.Cmd.READ_FIRMWARE_VERSION: b"1.9.04",
    const.Cmd.READ_PLATFORM_ID: b"esp32",
    const.Cmd.READ_CHECKUP: bytes([0, 0]),
    const.Cmd.READ_BATTERY_PERCENT: bytes([88]),
    const.Cmd.READ_BATTERY_VOLTAGE: bytes([37]),
}


class FakeHass:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        connection.device_available = True
        connection.client = FakeBleakClient(RESPONSES)
        self.client = client.VitesyBleClient(FakeHass(), "e8:2a:44:51:19:87")

    async def test_reads_natede_r0_and_skips_unsupported_commands(self) -> None:
        data = await self.client.read_all((const.FAMILY_NATEDE, const.REVISION_R0))

        self.assertAlmostEqual(data.sensors["temperature"], 16.7)
        self.assertAlmostEqual(data.sensors["humidity"], 73.6)
        self.assertAlmostEqual(data.sensors["dust"], 27.0)
        self.assertEqual(data.fan_speed, 42)
        self.assertEqual(data.internal_leds, 7)
        self.assertEqual(data.system_state, "run")
        self.assertTrue(data.wifi_connected)
        self.assertEqual(data.wifi_ssid, "Casa")
        self.assertEqual(data.wifi_bssid, "aa:bb:cc:dd:ee:ff")
        self.assertEqual(data.wifi_rssi, -80)
        self.assertEqual(data.firmware, "1.9.04")
        self.assertIsNone(data.platform_id)
        self.assertIsNone(data.checkup)

        codes = [write[0] for write in connection.client.writes]
        self.assertNotIn(const.Cmd.READ_PLATFORM_ID, codes)
        self.assertNotIn(const.Cmd.READ_CHECKUP, codes)
        self.assertNotIn(const.Cmd.WRITE_EAP_AUTHENTICATION, codes)

    async def test_reads_rev1_platform_checkup_and_firmware_versions(self) -> None:
        connection.client = FakeBleakClient(
            {
                **RESPONSES,
                const.Cmd.READ_FIRMWARE_VERSION: b"1.0.0\x00boot",
            }
        )
        data = await self.client.read_all((const.FAMILY_NATEDE, const.REVISION_R1))

        self.assertEqual(data.platform_id, "esp32")
        self.assertIsNotNone(data.checkup)
        self.assertEqual(data.firmware, "1.0.0")
        self.assertEqual(data.bootloader, "boot")

        codes = [write[0] for write in connection.client.writes]
        self.assertIn(const.Cmd.READ_PLATFORM_ID, codes)
        self.assertIn(const.Cmd.READ_CHECKUP, codes)

    async def test_reads_shelfy_battery(self) -> None:
        data = await self.client.read_all((const.FAMILY_SHELFY, const.REVISION_R0))
        self.assertEqual(data.battery_percent, 88)
        self.assertEqual(data.battery_voltage, 37)

    async def test_writes_fan_and_rejects_above_one_hundred(self) -> None:
        await self.client.set_fan_speed(100)
        self.assertEqual(connection.client.writes[-1], bytes([16, 1, 100]))

        with self.assertRaises(protocol.ProtocolError):
            await self.client.set_fan_speed(101)

    async def test_reconnects_after_disconnect(self) -> None:
        first = connection.client
        assert first is not None
        first.is_connected = False

        second = FakeBleakClient(RESPONSES)
        connection.client = second
        await self.client.set_fan_speed(50)

        self.assertEqual(second.writes[-1], bytes([16, 1, 50]))
        self.assertTrue(second.is_connected)

    async def test_reports_missing_device(self) -> None:
        connection.device_available = False
        with self.assertRaises(BleakError):
            await self.client.set_fan_speed(10)


if __name__ == "__main__":
    unittest.main()
