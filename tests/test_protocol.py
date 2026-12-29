"""Tests for the pure-Python Vitesy protocol layer.

These run with the standard library only; Home Assistant does not need to be
installed. Run with::

    python3 -m unittest discover -s homeassistant/tests
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "custom_components/vitesy_local"

# Load const/protocol without importing the package __init__, which needs Home
# Assistant to be installed.
_PACKAGE = "vitesy_protocol_test"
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
p = _load("protocol")
Cmd = const.Cmd
FAMILY_NATEDE = const.FAMILY_NATEDE
FAMILY_SHELFY = const.FAMILY_SHELFY
REVISION_R0 = const.REVISION_R0
REVISION_R1 = const.REVISION_R1


class FramingTests(unittest.TestCase):
    def test_encodes_request(self) -> None:
        self.assertEqual(p.encode_request(Cmd.WRITE_FAN_SPEED, b"\x64"), b"\x10\x01d")
        self.assertEqual(p.encode_request(Cmd.SENSORS), b"\xa6\x00")

    def test_rejects_oversized_payload(self) -> None:
        with self.assertRaises(p.ProtocolError):
            p.encode_request(Cmd.SENSORS, b"\x00" * 256)

    def test_parses_successful_response(self) -> None:
        payload = p.parse_response(bytes([0, 4, Cmd.SENSORS, 0, 0x00, 0xA7]))
        self.assertEqual(payload, b"\x00\xa7")

    def test_ignores_trailing_bytes(self) -> None:
        payload = p.parse_response(bytes([0, 3, Cmd.READ_FAN_SPEED, 0, 9, 9, 9]))
        self.assertEqual(payload, b"\x09")

    def test_rejects_status_and_error(self) -> None:
        with self.assertRaises(p.ProtocolError):
            p.parse_response(bytes([1, 2, Cmd.SENSORS, 0]))
        with self.assertRaises(p.ProtocolError):
            p.parse_response(bytes([0, 2, Cmd.SENSORS, 1]))

    def test_rejects_truncated_payload(self) -> None:
        with self.assertRaises(p.ProtocolError):
            p.parse_response(bytes([0, 6, Cmd.SENSORS, 0, 1, 2]))


class DiscoveryTests(unittest.TestCase):
    def test_parses_full_mac(self) -> None:
        parsed = p.parse_name("NAT112233445566")
        assert parsed is not None
        self.assertEqual(parsed.mac, "11:22:33:44:55:66")
        self.assertEqual(parsed.family, FAMILY_NATEDE)
        self.assertEqual(parsed.revision, REVISION_R0)

    def test_longest_prefix_wins(self) -> None:
        parsed = p.parse_name("NAT1-AABBCCDDEEFF")
        assert parsed is not None
        self.assertEqual(parsed.mac, "aa:bb:cc:dd:ee:ff")
        self.assertEqual(parsed.revision, REVISION_R1)

        parsed = p.parse_name("SLF0-001122334455")
        assert parsed is not None
        self.assertEqual(parsed.family, FAMILY_SHELFY)
        self.assertEqual(parsed.revision, REVISION_R0)

    def test_rejects_other_names(self) -> None:
        self.assertIsNone(p.parse_name("Foo"))
        self.assertIsNone(p.parse_name("NAT1122"))
        self.assertIsNone(p.parse_name("NAT11223344556-"))

    def test_signal_levels(self) -> None:
        self.assertEqual(p.signal_level(-120), "weak")
        self.assertEqual(p.signal_level(-100), "weak")
        self.assertEqual(p.signal_level(-80), "fair")
        self.assertEqual(p.signal_level(-60), "excellent")
        self.assertEqual(p.signal_level(-40), "excellent")

    def test_bitmask_indices(self) -> None:
        self.assertEqual(p.bitmask_indices(b"\x01\x80"), [0, 15])


class LongFieldTests(unittest.TestCase):
    def test_ssid_uses_one_overflow_chunk(self) -> None:
        requests = p.write_wifi_ssid("abcdefghijklmnopqrst")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], (Cmd.WRITE_WIFI_SSID, b"abcdefghijklmnopqr"))
        self.assertEqual(requests[1], (Cmd.WRITE_WIFI_SSID_OVERFLOW, b"st"))

    def test_password_always_writes_four_overflow_chunks(self) -> None:
        requests = p.write_wifi_password("x" * 20)
        self.assertEqual(len(requests), 5)
        self.assertEqual(requests[0][1], b"x" * 18)
        self.assertEqual(requests[1][1], b"xx")
        self.assertEqual(requests[4], (Cmd.WRITE_WIFI_PASSWORD_OVERFLOW, b""))

    def test_identity_uses_the_family_command(self) -> None:
        r0 = p.write_wifi_identity("user", natede_r0=True)
        self.assertEqual(r0[0][0], Cmd.WRITE_WIFI_IDENTITY)
        self.assertEqual(r0[1][0], Cmd.WRITE_WIFI_IDENTITY_OVERFLOW)

        rev1 = p.write_wifi_identity("user", natede_r0=False)
        self.assertEqual(rev1[0][0], Cmd.WRITE_WIFI_IDENTITY_REV1)
        self.assertEqual(rev1[1][0], Cmd.WRITE_WIFI_IDENTITY_OVERFLOW_REV1)

    def test_serial_number_uses_indexed_16_byte_chunks(self) -> None:
        requests = p.write_serial_number("0123456789abcdefghij")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0][1], b"\x000123456789abcdef")
        self.assertEqual(requests[1][1], b"\x01ghij")


class CommandTests(unittest.TestCase):
    def test_fan_speed_is_a_percentage(self) -> None:
        self.assertEqual(p.fan_speed_frame(0), bytes([16, 1, 0]))
        self.assertEqual(p.fan_speed_frame(100), bytes([16, 1, 100]))
        for value in (101, 255, -1):
            with self.assertRaises(p.ProtocolError):
                p.fan_speed_frame(value)

    def test_internal_leds(self) -> None:
        self.assertEqual(p.internal_leds_frame(42), bytes([17, 1, 42]))

    def test_natede_leds_mask_and_brightness(self) -> None:
        self.assertEqual(p.natede_led_mask(["uv", "bottom"]), 0b1001)
        self.assertEqual(p.natede_leds_frame(["uv", "bottom"], 2), bytes([48, 2, 9, 2]))

    def test_shelfy_leds_are_four_colors(self) -> None:
        frame = p.shelfy_leds_frame({"north": (1, 2, 3), "base": (9, 9, 9)})
        self.assertEqual(frame, bytes([18, 12, 1, 2, 3] + [9, 9, 9] * 3))

    def test_eteria_leds(self) -> None:
        self.assertEqual(p.eteria_leds_frame("off", (1, 2, 3)), bytes([18, 1, 0]))
        self.assertEqual(
            p.eteria_leds_frame("on", (1, 2, 3)), bytes([18, 4, 4, 1, 2, 3])
        )
        self.assertEqual(
            p.eteria_leds_frame("blink", (1, 2, 3), 0x1234),
            bytes([18, 6, 3, 1, 2, 3, 0x34, 0x12]),
        )

    def test_natede_mode(self) -> None:
        self.assertEqual(p.natede_mode_frame("breath"), bytes([18, 1, 2]))

    def test_wifi_security_maps_differ(self) -> None:
        self.assertEqual(p.legacy_security_code("open"), 6)
        self.assertEqual(p.rev1_security_code("open"), 0)
        with self.assertRaises(p.ProtocolError):
            p.legacy_security_code("wpa3_psk")

    def test_connect_wifi(self) -> None:
        self.assertEqual(p.connect_wifi("wpa2_psk"), bytes([90, 1, 3]))
        self.assertEqual(p.connect_wifi_rev1(0, "wpa3_psk"), bytes([90, 2, 0, 6]))
        self.assertEqual(p.connect_wifi_enterprise("peap"), bytes([90, 2, 2, 1]))

    def test_bssid(self) -> None:
        self.assertEqual(
            p.write_wifi_bssid("AA:BB:CC:DD:EE:FF"),
            bytes([88, 6, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF]),
        )
        with self.assertRaises(p.ProtocolError):
            p.write_wifi_bssid("not-a-mac")


class DecoderTests(unittest.TestCase):
    def test_sensors_follow_the_apk_order(self) -> None:
        payload = bytes.fromhex("00a702e0000000000000010e")
        values = p.decode_sensors(payload)
        self.assertAlmostEqual(values["temperature"], 16.7)
        self.assertAlmostEqual(values["humidity"], 73.6)
        self.assertAlmostEqual(values["co2"], 0.0)
        self.assertAlmostEqual(values["co"], 0.0)
        self.assertAlmostEqual(values["voc"], 0.0)
        self.assertAlmostEqual(values["dust"], 27.0)

    def test_negative_sensor_value(self) -> None:
        payload = b"\xff\x9c" + b"\x00" * 10
        self.assertAlmostEqual(p.decode_sensors(payload)["temperature"], -10.0)

    def test_short_sensor_payload(self) -> None:
        with self.assertRaises(p.ProtocolError):
            p.decode_sensors(b"\x00" * 10)

    def test_checkup_mask_quirk(self) -> None:
        checkup = p.decode_checkup(b"\xff\xff")
        self.assertTrue(checkup["esp32"])
        self.assertTrue(checkup["rtc"])
        self.assertEqual(checkup["conn"], 0x111)

    def test_addresses_and_mac(self) -> None:
        payload = bytes(range(12))
        self.assertEqual(
            p.decode_addresses(payload),
            {"device": "00:01:02:03:04:05", "wifi": "06:07:08:09:0a:0b"},
        )
        self.assertEqual(p.decode_mac_address(payload), "00:01:02:03:04:05")

    def test_firmware_versions_last_nul_wins(self) -> None:
        self.assertEqual(
            p.decode_firmware_versions(b"1.9.04\x00\x00boot"),
            {"firmware": "1.9.04", "bootloader": "boot"},
        )
        self.assertEqual(
            p.decode_firmware_versions(b"1.0"),
            {"firmware": "1.0", "bootloader": "1.0"},
        )
        with self.assertRaises(p.ProtocolError):
            p.decode_firmware_versions(b"\x00\x00")

    def test_firmware_metadata(self) -> None:
        payload = (1234).to_bytes(4, "big") + (0xDEADBEEF).to_bytes(4, "big")
        self.assertEqual(
            p.decode_firmware_metadata(payload),
            {"length": 1234, "crc": -559038737},
        )

    def test_access_point_legacy(self) -> None:
        network = p.decode_access_point(bytes([3, 0xB0]) + b"Casa")
        self.assertEqual(network["ssid"], "Casa")
        self.assertEqual(network["security"], "wpa2_psk")
        self.assertEqual(network["level"], "fair")
        self.assertTrue(network["protected"])

    def test_access_point_rev1(self) -> None:
        network = p.decode_access_point_info(
            bytes([0, 0xB0, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF])
        )
        self.assertEqual(network["security"], "open")
        self.assertEqual(network["bssid"], "aa:bb:cc:dd:ee:ff")
        self.assertFalse(network["protected"])

    def test_signed_byte_rssi(self) -> None:
        self.assertEqual(p.decode_signed_byte(bytes([176]), "RSSI"), -80)
        self.assertEqual(p.decode_signed_byte(bytes([0xA0]), "RSSI"), -96)
        self.assertEqual(p.decode_signed_byte(bytes([127]), "RSSI"), 127)
        self.assertEqual(p.decode_signed_byte(bytes([0]), "RSSI"), 0)
        with self.assertRaises(p.ProtocolError):
            p.decode_signed_byte(b"", "RSSI")

    def test_eteria_leds(self) -> None:
        self.assertEqual(
            p.decode_eteria_leds(bytes([4, 1, 2, 3])),
            {"mode": "on", "color": (1, 2, 3), "period_millis": 0},
        )
        self.assertEqual(
            p.decode_eteria_leds(bytes([3, 1, 2, 3, 0x34, 0x12])),
            {"mode": "blink", "color": (1, 2, 3), "period_millis": 0x1234},
        )
        self.assertEqual(
            p.decode_eteria_leds(bytes([0])),
            {"mode": "off", "color": None, "period_millis": 0},
        )

    def test_named_decoders(self) -> None:
        self.assertEqual(p.decode_system_state(bytes([4])), "run")
        self.assertEqual(p.decode_environment(bytes([2])), "staging")
        self.assertEqual(p.decode_regulatory_domain(bytes([1])), "etsi")
        self.assertEqual(p.decode_app_target(bytes([2])), "shelfy")
        self.assertIsNone(p.decode_app_target(bytes([99])))
        self.assertTrue(p.decode_boolean(bytes([1]), "flag"))
        self.assertFalse(p.decode_boolean(bytes([0]), "flag"))

    def test_led_animations(self) -> None:
        self.assertEqual(p.decode_led_animations(b"\x01\x80"), [0, 15])

    def test_enroll_statuses(self) -> None:
        self.assertEqual(
            p.decode_enroll_status_n0(bytes([3]))["status"], "subscribed_to_broker"
        )
        self.assertEqual(
            p.decode_enroll_status_n1(bytes([8]))["status"], "connected_to_broker"
        )
        self.assertEqual(
            p.decode_enroll_status_s0(bytes([5]))["status"], "connected_to_broker"
        )


class PackagingTests(unittest.TestCase):
    def test_manifest_is_loadable(self) -> None:
        manifest = json.loads(
            (ROOT / "custom_components/vitesy_local/manifest.json").read_text()
        )
        self.assertEqual(manifest["domain"], "vitesy_local")
        self.assertTrue(manifest["config_flow"])
        self.assertIn("bluetooth", manifest["dependencies"])
        self.assertTrue(manifest["bluetooth"])

    def test_modules_compile(self) -> None:
        for path in (ROOT / "custom_components/vitesy_local").glob("*.py"):
            compile(path.read_text(), str(path), "exec")


if __name__ == "__main__":
    unittest.main()
