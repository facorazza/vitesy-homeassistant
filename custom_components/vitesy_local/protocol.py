"""Vitesy BLE wire protocol, pure Python.

It has no Home Assistant or Bluetooth dependency so it can be unit-tested with
the standard library.

Requests on the wire::

    [command_code, payload_len, payload...]

Responses / notifications::

    [status, length, command_code, error_code, payload...]

``length`` counts the command and error bytes, so the payload is
``length - 2`` bytes (saturating at zero).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .const import Cmd, DEVICE_TYPE_NAMES, MAX_FAN_SPEED, NAME_PREFIXES

#: Largest payload that fits the one-byte length field.
MAX_PAYLOAD = 255

#: Smallest complete response header.
RESPONSE_HEADER = 4


class ProtocolError(Exception):
    """A rejected, truncated, or malformed protocol exchange."""


# Framing


def encode_request(code: int, payload: bytes = b"") -> bytes:
    """Header + payload, the normal request shape."""
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError("payload exceeds the one-byte length field")
    return bytes([code, len(payload)]) + payload


def encode_raw(payload: bytes) -> bytes:
    """Bytes written verbatim (firmware upload data only)."""
    return bytes(payload)


def command_of(packet: bytes) -> Optional[int]:
    """The command code a notification carries, if the packet is long enough."""
    return packet[2] if len(packet) >= 3 else None


def parse_response(packet: bytes) -> bytes:
    """Validate a notification and return its payload bytes.

    Raises :class:`ProtocolError` on a non-zero status, a non-zero error code,
    or a payload shorter than the declared length.
    """
    if len(packet) < RESPONSE_HEADER:
        raise ProtocolError(
            f"response is {len(packet)} bytes, need at least {RESPONSE_HEADER}"
        )
    status, length, error = packet[0], packet[1], packet[3]
    if status != 0 or error != 0:
        raise ProtocolError(
            f"command {packet[2]} rejected: status={status} error={error}"
        )
    wanted = length - 2 if length > 2 else 0
    available = len(packet) - RESPONSE_HEADER
    if available < wanted:
        raise ProtocolError("response payload truncated")
    return bytes(packet[RESPONSE_HEADER : RESPONSE_HEADER + wanted])


# Discovery: advertised names


@dataclass(frozen=True)
class ParsedName:
    family: str
    revision: str
    mac: str
    name: str

    @property
    def device_type_name(self) -> str:
        return DEVICE_TYPE_NAMES.get((self.family, self.revision), self.family)


_NAME_CACHE: dict[str, re.Pattern[bytes]] = {}


def _name_pattern(prefix: str) -> re.Pattern[bytes]:
    """Anchored prefix plus six explicit two-character MAC groups.

    The groups must be written out instead of using a repeated group: Python
    keeps only the final capture of ``(...){6}``, which would truncate the MAC
    to its last pair.
    """
    pattern = _NAME_CACHE.get(prefix)
    if pattern is None:
        group = rb"([0-9A-Za-z_]{2})"
        pattern = re.compile(rb"^" + re.escape(prefix.encode()) + group * 6 + rb"$")
        _NAME_CACHE[prefix] = pattern
    return pattern


def parse_name(name: str) -> Optional[ParsedName]:
    """Parse an advertised name into a device type and MAC.

    Mirrors ``Utils.matchDeviceName``: among all matching prefixes, the longest
    full match wins. Returns ``None`` for non-Vitesy advertisements.
    """
    raw = name.encode()
    best: Optional[tuple[int, ParsedName]] = None
    for prefix, (family, revision) in NAME_PREFIXES:
        match = _name_pattern(prefix).match(raw)
        if match is None:
            continue
        groups = [group.decode() for group in match.groups()]
        mac = ":".join(groups).lower()
        parsed = ParsedName(family, revision, mac, name)
        matched = len(match.group(0))
        if best is None or matched > best[0]:
            best = (matched, parsed)
    return best[1] if best else None


def signal_level(rssi: int) -> str:
    """Coarse RSSI bucket, exactly as ``Utils.getSignalLevel``."""
    low, high, levels = -110, -55, 4
    count = high - low + 1
    if rssi < low:
        return "weak"
    if rssi > high:
        return "excellent"
    bucket = ((rssi - low) * levels) // count
    return ("weak", "good", "fair", "excellent")[min(bucket, 3)]


def bitmask_indices(payload: bytes) -> list[int]:
    """Indices of set bits in the first two bytes, walked LSB-first per byte."""
    indices: list[int] = []
    for byte_index, byte in enumerate(payload[:2]):
        value = byte
        for bit in range(8):
            if value & 1:
                indices.append(byte_index * 8 + bit)
            value >>= 1
    return indices


# Long-field builders (MessageStartEncoder / MessageEndEncoder / parts)

MESSAGE_START_BYTES = 18
MESSAGE_CHUNK_BYTES = 14


def message_start(value: str) -> bytes:
    raw = value.encode()
    return raw[: min(len(raw), MESSAGE_START_BYTES)]


def message_end(value: str, part: int) -> bytes:
    """One 14-byte overflow chunk; empty when the part is past the end."""
    raw = value.encode()
    start = MESSAGE_START_BYTES + part * MESSAGE_CHUNK_BYTES
    if start >= len(raw):
        return b""
    return raw[start : start + MESSAGE_CHUNK_BYTES]


def message_part(index: int, chunk_size: int, full_message: str) -> bytes:
    """Indexed chunk used by MessagePartEncoder for token/serial fields."""
    raw = full_message.encode()
    start = index * chunk_size
    out = bytearray([index])
    if start < len(raw):
        out.extend(raw[start : start + chunk_size])
    return bytes(out)


def long_write(
    start_code: int, overflow_code: int, value: str, parts: int
) -> list[tuple[int, bytes]]:
    """Start command plus a fixed number of overflow commands."""
    requests = [(start_code, message_start(value))]
    requests.extend((overflow_code, message_end(value, part)) for part in range(parts))
    return requests


def write_user_id(value: str) -> list[tuple[int, bytes]]:
    return long_write(Cmd.WRITE_USER_ID, Cmd.WRITE_USER_ID_OVERFLOW, value, 1)


def write_wifi_ssid(ssid: str) -> list[tuple[int, bytes]]:
    return long_write(Cmd.WRITE_WIFI_SSID, Cmd.WRITE_WIFI_SSID_OVERFLOW, ssid, 1)


def write_wifi_password(password: str) -> list[tuple[int, bytes]]:
    # The app always writes four parts, capping the password at 74 bytes.
    return long_write(
        Cmd.WRITE_WIFI_PASSWORD, Cmd.WRITE_WIFI_PASSWORD_OVERFLOW, password, 4
    )


def write_wifi_identity(identity: str, natede_r0: bool) -> list[tuple[int, bytes]]:
    if natede_r0:
        return long_write(
            Cmd.WRITE_WIFI_IDENTITY, Cmd.WRITE_WIFI_IDENTITY_OVERFLOW, identity, 1
        )
    return long_write(
        Cmd.WRITE_WIFI_IDENTITY_REV1, Cmd.WRITE_WIFI_IDENTITY_OVERFLOW_REV1, identity, 1
    )


def write_serial_number(value: str) -> list[tuple[int, bytes]]:
    count = len(value) // 16 + 1
    return [
        (Cmd.WRITE_SERIAL_NUMBER, message_part(index, 16, value))
        for index in range(count)
    ]


def write_enroll_token(value: str) -> list[tuple[int, bytes]]:
    count = len(value) // 16 + 1
    return [
        (Cmd.WRITE_ENROLL_TOKEN_PART, message_part(index, 16, value))
        for index in range(count)
    ]


# Wi-Fi security maps

LEGACY_SECURITY_CODES = {
    "wep_open": 0,
    "wep_shared": 1,
    "wpa_psk": 2,
    "wpa2_psk": 3,
    "wpa_enterprise": 4,
    "wpa2_enterprise": 5,
    "open": 6,
    "wpa_wpa2_psk_mixed": 7,
}

REV1_SECURITY_CODES = {
    "open": 0,
    "wep_shared": 1,
    "wpa_psk": 2,
    "wpa2_psk": 3,
    "wpa_wpa2_psk_mixed": 4,
    "wpa2_enterprise": 5,
    "wpa3_psk": 6,
    "wpa2_wpa3_psk_mixed": 7,
}

#: ``EapMethod`` -> byte used inside ConnectWiFiRev1 mode 2.
EAP_CONNECT_CODES = {"tls": 0, "peap": 1, "ttls": 2}


def legacy_security_code(security: str) -> int:
    if security not in LEGACY_SECURITY_CODES:
        raise ProtocolError(f"{security} cannot be encoded by ConnectWiFi (Natede R0)")
    return LEGACY_SECURITY_CODES[security]


def rev1_security_code(security: str) -> int:
    if security not in REV1_SECURITY_CODES:
        raise ProtocolError(f"{security} cannot be encoded by ConnectWiFiRev1")
    return REV1_SECURITY_CODES[security]


# Command builders


def fan_speed_frame(speed: int) -> bytes:
    """WriteFanSpeed (16): one percentage byte, 0-100."""
    if not 0 <= speed <= MAX_FAN_SPEED:
        raise ProtocolError(
            f"fan speed {speed} is outside the accepted range 0-{MAX_FAN_SPEED}"
        )
    return encode_request(Cmd.WRITE_FAN_SPEED, bytes([speed]))


def internal_leds_frame(percentage: int) -> bytes:
    """WriteInternalLeds (17): one brightness byte."""
    if not 0 <= percentage <= 255:
        raise ProtocolError(f"internal LED value {percentage} does not fit a byte")
    return encode_request(Cmd.WRITE_INTERNAL_LEDS, bytes([percentage]))


def natede_led_mask(leds: list[str]) -> int:
    bits = {"uv": 0b1000, "top": 0b0100, "mid": 0b0010, "bottom": 0b0001}
    mask = 0
    for led in leds:
        mask |= bits.get(led, 0)
    return mask


def natede_leds_frame(leds: list[str], brightness: int) -> bytes:
    return encode_request(Cmd.WRITE_LEDS_N0, bytes([natede_led_mask(leds), brightness]))


def shelfy_leds_frame(colors: dict[str, tuple[int, int, int]]) -> bytes:
    base = colors.get("base", (255, 255, 255))
    payload = bytearray()
    for cardinal in ("north", "east", "south", "west"):
        payload.extend(colors.get(cardinal, base))
    return encode_request(Cmd.WRITE_LEDS_S0, bytes(payload))


def eteria_leds_frame(
    mode: str, color: tuple[int, int, int], period_millis: int = 0
) -> bytes:
    r, g, b = color
    if mode == "off":
        payload = bytes([0])
    elif mode == "on":
        payload = bytes([4, r, g, b])
    else:  # breath / blink
        period = period_millis & 0xFFFF
        payload = bytes(
            [2 if mode == "breath" else 3, r, g, b, period & 0xFF, period >> 8]
        )
    return encode_request(Cmd.WRITE_LEDS_E0, payload)


def natede_mode_frame(mode: str) -> bytes:
    codes = {"off": 0, "breath": 2, "blink": 3, "on": 4}
    return encode_request(Cmd.WRITE_LEDS_N1, bytes([codes.get(mode, 0)]))


def write_regulatory_domain(domain: str, natede_r0: bool) -> bytes:
    code = {"fcc": 0, "etsi": 1, "telec": 2}.get(domain)
    if code is None:
        raise ProtocolError(f"unknown regulatory domain {domain}")
    command = (
        Cmd.WRITE_REGULATORY_DOMAIN_N0 if natede_r0 else Cmd.WRITE_REGULATORY_DOMAIN
    )
    return encode_request(command, bytes([code]))


def write_system_state(state: str) -> bytes:
    code = {
        "startup": 1,
        "idle": 2,
        "standby": 3,
        "run": 4,
        "cert_delete": 5,
        "error": 0xFF,
        "boot_startup": 0xF0,
        "boot_idle": 0xF1,
        "boot_download": 0xF2,
    }.get(state)
    if code is None:
        raise ProtocolError(f"unknown system state {state}")
    return encode_request(Cmd.WRITE_SYSTEM_STATE, bytes([code]))


def write_time(unix_seconds: int) -> bytes:
    return encode_request(
        Cmd.WRITE_TIME, (unix_seconds & 0xFFFFFFFF).to_bytes(4, "big")
    )


def write_wifi_bssid(bssid: str) -> bytes:
    try:
        payload = bytes(int(part, 16) for part in bssid.split(":"))
    except ValueError as err:
        raise ProtocolError(f"invalid BSSID {bssid!r}") from err
    if len(payload) != 6:
        raise ProtocolError(f"invalid BSSID {bssid!r}")
    return encode_request(Cmd.WRITE_WIFI_BSSID, payload)


def connect_wifi(security: str) -> bytes:
    return encode_request(Cmd.CONNECT_WIFI, bytes([legacy_security_code(security)]))


def connect_wifi_rev1(mode: int, security: str) -> bytes:
    return encode_request(
        Cmd.CONNECT_WIFI_REV1, bytes([mode, rev1_security_code(security)])
    )


def connect_wifi_enterprise(method: str) -> bytes:
    if method not in EAP_CONNECT_CODES:
        raise ProtocolError(f"unknown EAP method {method}")
    return encode_request(Cmd.CONNECT_WIFI_REV1, bytes([2, EAP_CONNECT_CODES[method]]))


# Payload decoders


def decode_sensors(payload: bytes) -> dict[str, float]:
    """Command 166: six big-endian signed 16-bit values, each divided by 10.

    Wire order follows the APK's ``SensorsDecoder`` (temperature first, dust
    last), not the declaration order of ``SensorsResult``.
    """
    if len(payload) < 12:
        raise ProtocolError("sensor payload truncated")
    fields = ("temperature", "humidity", "co2", "co", "voc", "dust")
    out: dict[str, float] = {}
    for index, field in enumerate(fields):
        offset = index * 2
        value = int.from_bytes(payload[offset : offset + 2], "big", signed=True)
        out[field] = value / 10.0
    return out


def decode_checkup(payload: bytes) -> dict[str, object]:
    """Command 137: two self-test flag bytes."""
    if len(payload) < 2:
        raise ProtocolError("checkup payload truncated")
    first, second = payload[0], payload[1]
    signed_second = second - 256 if second > 127 else second
    return {
        "esp32": bool(first & 0x80),
        "ntc": bool(first & 0x40),
        "vdd": bool(first & 0x20),
        "vcc": bool(first & 0x10),
        "voc": bool(first & 0x08),
        "hum": bool(first & 0x04),
        "ext": bool(first & 0x02),
        "ble": bool(first & 0x01),
        "rtc": bool(second & 0x80),
        "btn": bool(second & 0x40),
        # The APK shifts a signed Java byte and masks with 0x111, so the sign
        # extension matters for bytes with bit 7 set. Replicated for fidelity.
        "conn": (signed_second >> 3) & 0x111,
    }


def hex_join(data: bytes) -> str:
    return ":".join(f"{byte:02x}" for byte in data)


def decode_addresses(payload: bytes) -> dict[str, str]:
    """Command 141: two six-byte MACs."""
    if len(payload) < 12:
        raise ProtocolError("addresses payload truncated")
    return {"device": hex_join(payload[0:6]), "wifi": hex_join(payload[6:12])}


def decode_mac_address(payload: bytes) -> str:
    if len(payload) < 6:
        raise ProtocolError("mac address payload truncated")
    return hex_join(payload[0:6])


def decode_firmware_versions(payload: bytes) -> dict[str, str]:
    """Command 138 on Rev1/Smeg/Shelfy: firmware NUL bootloader.

    Firmware is everything before the first NUL; bootloader is everything after
    the *last* NUL. With no NUL both strings are the whole payload.
    """
    end = _rposition(payload, lambda byte: byte != 0)
    if end is None:
        raise ProtocolError("firmware versions payload is all NUL")
    trimmed = payload[: end + 1]
    firmware_end = trimmed.find(0)
    bootloader_start = _rposition(trimmed, lambda byte: byte == 0)
    firmware = trimmed if firmware_end < 0 else trimmed[:firmware_end]
    bootloader = (
        trimmed if bootloader_start is None else trimmed[bootloader_start + 1 :]
    )
    return {
        "firmware": _decode_string(firmware),
        "bootloader": _decode_string(bootloader),
    }


def _rposition(data: bytes, predicate) -> Optional[int]:
    for index in range(len(data) - 1, -1, -1):
        if predicate(data[index]):
            return index
    return None


def decode_firmware_metadata(payload: bytes) -> dict[str, int]:
    """Command 132 / 4: big-endian 32-bit length followed by CRC."""
    if len(payload) < 8:
        raise ProtocolError("firmware metadata payload truncated")
    return {
        "length": int.from_bytes(payload[0:4], "big", signed=True),
        "crc": int.from_bytes(payload[4:8], "big", signed=True),
    }


LEGACY_SECURITY_NAMES: dict[int, str] = {
    0: "wep_open",
    1: "wep_shared",
    2: "wpa_psk",
    3: "wpa2_psk",
    4: "wpa_enterprise",
    5: "wpa2_enterprise",
    6: "open",
    7: "wpa_wpa2_psk_mixed",
}

REV1_SECURITY_NAMES: dict[int, str] = {
    0: "open",
    1: "wep_shared",
    2: "wpa_psk",
    3: "wpa2_psk",
    4: "wpa_wpa2_psk_mixed",
    5: "wpa2_enterprise",
    6: "wpa3_psk",
    7: "wpa2_wpa3_psk_mixed",
}


def decode_access_point(payload: bytes) -> dict[str, object]:
    """Command 220 on Natede R0: security, RSSI, SSID."""
    if len(payload) < 2:
        raise ProtocolError("access point payload truncated")
    security = LEGACY_SECURITY_NAMES.get(payload[0])
    if security is None:
        raise ProtocolError(f"unknown legacy Wi-Fi security code {payload[0]}")
    signed_rssi = signed_byte(payload[1])
    return {
        "ssid": _decode_string(payload[2:]),
        "security": security,
        "level": signal_level(signed_rssi),
        "bssid": None,
        "protected": security not in ("wep_open", "open"),
    }


def decode_access_point_info(payload: bytes) -> dict[str, object]:
    """Command 220 on Rev1: security, RSSI, optional BSSID."""
    if len(payload) < 2:
        raise ProtocolError("access point payload truncated")
    security = REV1_SECURITY_NAMES.get(payload[0])
    if security is None:
        raise ProtocolError(f"unknown Wi-Fi security code {payload[0]}")
    signed_rssi = signed_byte(payload[1])
    return {
        "ssid": "",
        "security": security,
        "level": signal_level(signed_rssi),
        "bssid": hex_join(payload[2:8]) if len(payload) >= 8 else None,
        "protected": security != "open",
    }


SYSTEM_STATE_NAMES: dict[int, str] = {
    1: "startup",
    2: "idle",
    3: "standby",
    4: "run",
    5: "cert_delete",
    0xFF: "error",
    0xF0: "boot_startup",
    0xF1: "boot_idle",
    0xF2: "boot_download",
}

ENVIRONMENT_NAMES: dict[int, str] = {0: "prod", 1: "utility", 2: "staging"}

REGULATORY_DOMAIN_NAMES: dict[int, str] = {0: "fcc", 1: "etsi", 2: "telec"}

APP_TARGET_NAMES: dict[int, str] = {1: "hub", 2: "shelfy", 3: "eteria"}


def decode_single_byte(payload: bytes, what: str) -> int:
    if len(payload) < 1:
        raise ProtocolError(f"{what} payload truncated")
    return payload[0]


def signed_byte(value: int) -> int:
    """Two's complement for a single byte, so 176 reads as -80."""
    return value - 256 if value > 127 else value


def decode_signed_byte(payload: bytes, what: str) -> int:
    return signed_byte(decode_single_byte(payload, what))


def decode_boolean(payload: bytes, what: str) -> bool:
    return decode_single_byte(payload, what) != 0


def decode_system_state(payload: bytes) -> str:
    code = decode_single_byte(payload, "system state")
    name = SYSTEM_STATE_NAMES.get(code)
    if name is None:
        raise ProtocolError(f"unknown system state {code}")
    return name


def decode_environment(payload: bytes) -> str:
    code = decode_single_byte(payload, "environment")
    name = ENVIRONMENT_NAMES.get(code)
    if name is None:
        raise ProtocolError(f"unknown environment {code}")
    return name


def decode_regulatory_domain(payload: bytes) -> str:
    code = decode_single_byte(payload, "regulatory domain")
    return REGULATORY_DOMAIN_NAMES.get(code, "unknown")


def decode_app_target(payload: bytes) -> Optional[str]:
    code = decode_single_byte(payload, "app target")
    return APP_TARGET_NAMES.get(code)


def decode_led_animations(payload: bytes) -> list[int]:
    """Command 251: active animation indices from a two-byte bitmask."""
    return bitmask_indices(payload[:2])


def decode_message(payload: bytes) -> str:
    return _decode_string(payload)


def _decode_string(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def decode_eteria_leds(payload: bytes) -> dict[str, object]:
    """Command 146: mode, optional RGB color, optional LE period."""
    if len(payload) < 1:
        raise ProtocolError("LED mode payload truncated")
    code = payload[0]
    mode = {2: "breath", 3: "blink", 4: "on"}.get(code, "off")
    if mode == "off" or len(payload) < 4:
        return {"mode": mode, "color": None, "period_millis": 0}
    period = int.from_bytes(payload[4:6], "little") if len(payload) >= 6 else 0
    return {
        "mode": mode,
        "color": (payload[1], payload[2], payload[3]),
        "period_millis": period,
    }


def decode_enroll_status_n0(payload: bytes) -> dict[str, object]:
    step = _signed_byte(payload, "enroll step")
    status = {1: "started", 2: "connected_to_server", 3: "subscribed_to_broker"}.get(
        step
    )
    return {"step": step, "status": status}


def decode_enroll_status_n1(payload: bytes) -> dict[str, object]:
    step = _signed_byte(payload, "enroll step")
    if 0 <= step <= 6:
        status = "started"
    elif step == 7:
        status = "connected_to_server"
    elif step == 8:
        status = "connected_to_broker"
    else:
        status = None
    return {"step": step, "status": status}


def decode_enroll_status_s0(payload: bytes) -> dict[str, object]:
    step = _signed_byte(payload, "enroll step")
    if 0 <= step <= 2:
        status = "started"
    elif step == 3:
        status = "connected_to_server"
    elif step == 4:
        status = "subscribed_to_broker"
    elif step == 5:
        status = "connected_to_broker"
    else:
        status = None
    return {"step": step, "status": status}


def _signed_byte(payload: bytes, what: str) -> int:
    value = decode_single_byte(payload, what)
    return value - 256 if value > 127 else value
