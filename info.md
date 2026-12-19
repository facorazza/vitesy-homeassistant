# Vitesy Local

Local-only Home Assistant integration for Vitesy air purifiers and monitors.

Vitesy devices expose a small Bluetooth LE protocol. This integration talks to
them directly through Home Assistant's Bluetooth stack, with no cloud account
and no outbound traffic.

## Features

- Temperature, humidity, CO2, CO, VOC and dust sensors
- Fan control with a 0-100 % slider
- Internal LED brightness
- Wi-Fi connection diagnostics (SSID, BSSID, RSSI)
- Firmware, platform and system-state diagnostics
- Shelfy battery level
- Automatic Bluetooth discovery plus manual setup by address

## Supported devices

| Advertised name | Device |
| --- | --- |
| `NAT` | Natede R0 |
| `NAT1-` | Natede R1 |
| `NAT2-` | Natede R2 |
| `ET0-` | Eteria R0 |
| `SMGHM-`, `SmegAria` | Smeg Hood Monitor R0 |
| `SLF0-` | Shelfy R0 |
| `SLF1-` | Shelfy R1 |

## Requirements

- Home Assistant 2024.12 or newer
- A Bluetooth adapter or ESPHome Bluetooth proxy managed by Home Assistant
- Only one BLE connection per device: disconnect the official app first

See the [README](README.md) for installation and entity details.
