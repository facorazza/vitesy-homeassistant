# Vitesy Local for Home Assistant

A local-only custom integration for Vitesy BLE devices. It uses Home
Assistant's Bluetooth stack and never contacts a Vitesy server. Requires Home
Assistant 2024.12 or newer.

## HACS installation

Vitesy Local is available from the HACS default repository:

1. Open **HACS → Integrations**.
2. Search for **Vitesy Local** and install it.
3. Restart Home Assistant.

If it does not appear in your version of HACS, add it as a custom repository
first:

1. Open **HACS → Integrations** and choose **Custom repositories** from the menu (⋮).
2. Add `https://github.com/facorazza/vitesy-homeassistant` with category **Integration**.
3. Search for **Vitesy Local**, install it, and restart Home Assistant.

Updates are then delivered through HACS like any other custom integration.

## Manual installation

Copy the component into your Home Assistant configuration:

```sh
cp -r custom_components/vitesy_local /path/to/homeassistant/config/custom_components/
```

Restart Home Assistant, then add **Vitesy Local** from **Settings → Devices &
services**. Devices advertising a supported name are discovered automatically:

| Advertised prefix | Device |
| --- | --- |
| `NAT` | Natede R0 |
| `NAT1-` | Natede R1 |
| `NAT2-` | Natede R2 |
| `ET0-` | Eteria R0 |
| `SMGHM-`, `SmegAria` | Smeg Hood Monitor R0 |
| `SLF0-` | Shelfy R0 |
| `SLF1-` | Shelfy R1 |

Manual setup asks for the Bluetooth address and the model. The polling interval
defaults to 10 seconds and can be changed in the integration options. If you
need the address, scan from the Home Assistant host:

```sh
bluetoothctl scan on
```

The Vitesy advertisement is named after its MAC, for example
`NATE82A44511987` (Natede R0, `e8:2a:44:51:19:87`).

### Bluetooth adapter

The integration uses Home Assistant's Bluetooth stack, so it works with any
adapter Home Assistant already manages: a local USB BLE dongle, the host's
built-in adapter, or an ESPHome Bluetooth proxy. No adapter is hardcoded and no
extra Python package is required. Home Assistant picks the best route through
`async_ble_device_from_address`, and the client reconnects through the same
adapter if the link drops.

Only one BLE central can hold the device connection at a time. Disconnect the
official app or the Android client before letting Home Assistant connect. If
the device is asleep, it reconnects on the next poll after it advertises again.

## Entities

| Platform | Entity | Notes |
| --- | --- | --- |
| `sensor` | Temperature, humidity, CO2, CO, VOC, dust | Decoded from command 166 |
| `fan` | Fan | Natede R0 firmware 1.9.04 only; percentage 0-100 |
| `number` | Internal LED brightness | Natede R0 firmware 1.9.04 only; 0-100 |
| `binary_sensor` | Wi-Fi connected | Command 218 |
| `sensor` | Fan speed, LED brightness, system state, Wi-Fi SSID/RSSI/BSSID, firmware, bootloader, platform id | Diagnostic |
| `sensor` | Battery | Shelfy only |

A Natede R0 does not implement checkup (137) or platform id (142), so the
integration does not send those commands to it.

### Verified writes

Writable entities are only created for combinations that have been verified on
hardware:

| Device | Firmware | Verified writes | Observed effect |
| --- | --- | --- | --- |
| Natede R0 | 1.9.04 | Fan speed 0-100 %, internal LED brightness 0-100 % | Writes apply to the device; fan speeds of 101 % and above are rejected with an error |

All other models and firmware versions expose fan speed and LED brightness as
read-only diagnostic sensors.

## Protocol

`protocol.py` implements the BLE wire protocol and has no Home Assistant
dependency.

The tests use only the standard library:

```sh
python3 -m unittest discover -s tests
```

## Limitations

- One BLE connection per device; Home Assistant's adapter must be able to reach
  the device.
- Wi-Fi credential writes and firmware flashing are not exposed as entities.
- Sensor values are polled; the device also streams them, but the integration
  uses request/response to keep one outstanding command at a time.

## License

MIT. See [LICENSE](LICENSE).
