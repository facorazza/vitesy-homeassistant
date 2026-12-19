"""Constants for the Vitesy Local integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "vitesy_local"

CONF_ADDRESS: Final = "address"
CONF_FAMILY: Final = "family"
CONF_REVISION: Final = "revision"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_DEVICE_TYPE: Final = "device_type"

MANUFACTURER: Final = "Vitesy"

#: Highest fan speed the device accepts. The payload is a percentage, not a
#: raw 0-255 PWM value; a Natede R0 on firmware 1.9.04 rejects 101+ with
#: ``status 0, error 1``.
MAX_FAN_SPEED: Final = 100

#: The only device/firmware combination whose writes are verified on hardware.
#: Other models and firmware versions stay read-only.
VERIFIED_WRITE_FIRMWARE: Final = "1.9.04"

EVENT_RAW_RESPONSE: Final = "vitesy_local_raw_response"

# GATT identifiers shared by every supported device.
SERVICE_UUID: Final = "c954c6e6-3016-4416-a72f-b184a4f039e0"
MAIN_CHARACTERISTIC_UUID: Final = "2b3247fd-28db-413c-934f-aa4c271984c9"
DATA_CHARACTERISTIC_UUID: Final = "09bf2c52-d1d9-c0b7-4145-475964544307"


class Cmd:
    """Command codes, decimal, as used by the Vitesy app."""

    SENSORS = 166

    WRITE_USER_ID = 96
    WRITE_USER_ID_OVERFLOW = 97

    WRITE_WIFI_SSID = 80
    WRITE_WIFI_SSID_OVERFLOW = 81
    READ_WIFI_SSID = 208
    READ_WIFI_SSID_OVERFLOW = 209

    WRITE_WIFI_PASSWORD = 82
    WRITE_WIFI_PASSWORD_OVERFLOW = 83
    READ_WIFI_PASSWORD = 210
    READ_WIFI_PASSWORD_OVERFLOW = 211

    WRITE_INTERNAL_LEDS = 17
    READ_INTERNAL_LEDS = 145

    WRITE_FAN_SPEED = 16
    READ_FAN_SPEED = 144

    CONNECT_WIFI = 90
    READ_FIRMWARE_VERSION = 138
    RESTART = 3
    RESTART_WIFI = 91
    RESET_WIFI = 95
    READ_WIFI_CONNECTED = 218

    WIFI_ACCESS_POINTS_COUNT = 92
    WIFI_READ_ACCESS_POINT = 220
    WIFI_READ_ACCESS_POINT_END = 221

    WRITE_LEDS_N0 = 48
    WRITE_REGULATORY_DOMAIN_N0 = 99
    READ_REGULATORY_DOMAIN = 227
    WRITE_EAP_AUTHENTICATION = 89

    WRITE_WIFI_IDENTITY = 85
    WRITE_WIFI_IDENTITY_OVERFLOW = 86
    READ_WIFI_IDENTITY = 213
    READ_WIFI_IDENTITY_OVERFLOW = 214
    WRITE_WIFI_IDENTITY_REV1 = 84
    WRITE_WIFI_IDENTITY_OVERFLOW_REV1 = 85

    WRITE_TIME = 11
    READ_SYSTEM_STATE = 130
    WRITE_SYSTEM_STATE = 2

    READ_ADDRESSES = 141
    READ_ENVIRONMENT = 143
    WRITE_ENVIRONMENT = 15

    WRITE_WIFI_BSSID = 88
    READ_WIFI_BSSID = 216
    READ_WIFI_RSSI = 217

    WRITE_LEDS_N1 = 18
    WRITE_LEDS_S0 = 18
    WRITE_LEDS_E0 = 18
    READ_CHECKUP = 137

    WRITE_REGULATORY_DOMAIN = 94
    READ_ENROLL_TOKEN_PART = 224
    WRITE_ENROLL_TOKEN_PART = 96
    CONNECT_WIFI_REV1 = 90
    READ_BOOTLOADER_AND_FIRMWARE_VERSIONS = 138
    ENROLL_N1 = 98
    ENROLL_S0 = 98
    READ_PLATFORM_ID = 142
    READ_APP_INFO = 132
    READ_APP_INFO_S0 = 4
    READ_LEDS_E0 = 146
    RESET_DEVICE = 99
    WRITE_TARGET = 32
    UPDATE_FIRMWARE_OTA = 112
    READ_TARGET = 160

    READ_BATTERY_PERCENT = 160
    READ_BATTERY_VOLTAGE = 161
    READ_LED_ANIMATIONS = 251
    WRITE_LED_ANIMATIONS = 123

    WRITE_APP_MODEL_ID = 100
    READ_APP_MODEL_ID = 228
    WRITE_SERIAL_NUMBER = 101
    READ_SERIAL_NUMBER = 229
    WRITE_CATEGORY_ID = 102
    READ_CATEGORY_ID = 230


# Device families and revisions.
FAMILY_NATEDE = "natede"
FAMILY_ETERIA = "eteria"
FAMILY_SMEG = "smeg_hood_monitor"
FAMILY_SHELFY = "shelfy"

REVISION_R0 = "r0"
REVISION_R1 = "r1"
REVISION_R2 = "r2"

#: (family, revision) pairs, in the APK's AvailableDeviceTypes order.
DEVICE_TYPES: Final[tuple[tuple[str, str], ...]] = (
    (FAMILY_NATEDE, REVISION_R0),
    (FAMILY_NATEDE, REVISION_R1),
    (FAMILY_NATEDE, REVISION_R2),
    (FAMILY_ETERIA, REVISION_R0),
    (FAMILY_SMEG, REVISION_R0),
    (FAMILY_SHELFY, REVISION_R0),
    (FAMILY_SHELFY, REVISION_R1),
)

DEVICE_TYPE_NAMES: Final[dict[tuple[str, str], str]] = {
    (FAMILY_NATEDE, REVISION_R0): "Natede",
    (FAMILY_NATEDE, REVISION_R1): "Natede Smart",
    (FAMILY_NATEDE, REVISION_R2): "Natede Smart",
    (FAMILY_ETERIA, REVISION_R0): "Eteria",
    (FAMILY_SMEG, REVISION_R0): "SmegAria",
    (FAMILY_SHELFY, REVISION_R0): "Shelfy",
    (FAMILY_SHELFY, REVISION_R1): "Shelfy",
}

DEFAULT_SCAN_INTERVAL: Final = 10
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300
SLOW_INTERVAL_FACTOR: Final = 30
REQUEST_TIMEOUT: Final = 10.0
CONNECT_TIMEOUT: Final = 15.0

# Advertised-name prefixes, from UtilsKt.getBlePrefixes (order matters only
# for exotic names that match several prefixes at the same length).
NAME_PREFIXES: Final[tuple[tuple[str, tuple[str, str]], ...]] = (
    ("NAT", (FAMILY_NATEDE, REVISION_R0)),
    ("NAT1-", (FAMILY_NATEDE, REVISION_R1)),
    ("NAT2-", (FAMILY_NATEDE, REVISION_R2)),
    ("ET0-", (FAMILY_ETERIA, REVISION_R0)),
    ("SMGHM-", (FAMILY_SMEG, REVISION_R0)),
    ("SmegAria", (FAMILY_SMEG, REVISION_R0)),
    ("SLF0-", (FAMILY_SHELFY, REVISION_R0)),
    ("SLF1-", (FAMILY_SHELFY, REVISION_R1)),
)
