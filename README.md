# autopi-ha - AutoPi vehicle telematics for Home Assistant

[![HACS Default](https://img.shields.io/badge/HACS-Default-orange.svg?style=flat-square)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/rknightion/autopi-ha.svg?style=flat-square)](https://github.com/rknightion/autopi-ha/releases)
[![Documentation](https://img.shields.io/badge/docs-m7kni.io-003f40.svg?style=flat-square)](https://m7kni.io/autopi-ha/)
[![Tests](https://github.com/rknightion/autopi-ha/actions/workflows/tests.yml/badge.svg)](https://github.com/rknightion/autopi-ha/actions/workflows/tests.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/rknightion/autopi-ha/badge)](https://scorecard.dev/viewer/?uri=github.com/rknightion/autopi-ha)
[![License](https://img.shields.io/github/license/rknightion/autopi-ha.svg?style=flat-square)](LICENSE)

Home Assistant custom integration for [AutoPi.io](https://autopi.io) vehicle telematics, distributed through the default HACS store. It polls the AutoPi cloud API to expose GPS location, trip summaries, OBD-II diagnostics, EV high-voltage battery telemetry, fleet alerts, and vehicle events as native Home Assistant devices and entities.

This integration is read-only and uses cloud polling (`cloud_polling`, Home Assistant Silver quality scale). It requires an AutoPi account and outbound internet access; it does not send commands to vehicles or run offline. See [When to use this](https://m7kni.io/autopi-ha/comparison/) for scope boundaries.

## How it works

```mermaid
flowchart LR
    device["AutoPi device (OBD-II and GPS)"] --> api["AutoPi Cloud API (read-only APIToken)"]
    api --> coordinator["Home Assistant AutoPi coordinator"]
    coordinator --> tracker["Device tracker (GPS location)"]
    coordinator --> sensors["Sensors and binary sensors (OBD-II, EV, trips)"]
    coordinator --> events["Event entities (vehicle, DTC and RFID)"]
```

Each vehicle in your AutoPi account is registered as a Home Assistant device. Telemetry sensors are created dynamically from the data fields each vehicle actually reports, so unused OBD-II or EV fields do not clutter your instance.

## Quick start

### Prerequisites

- Home Assistant `2026.12.0` or newer
- An active AutoPi account with an API token generated at [my.autopi.io](https://my.autopi.io) (**Account Settings -> API Tokens**)
- At least one AutoPi device installed in a vehicle

### Install via HACS (recommended)

If you are new to HACS, [install and configure HACS](https://www.hacs.xyz/docs/use/download/prerequisites/) first.

[![Open your Home Assistant instance and install AutoPi from the default HACS store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=rknightion&repository=autopi-ha&category=integration)

1. Open **HACS** in the Home Assistant sidebar and search for **AutoPi**.
2. Open the integration and select **Download**.
3. Restart Home Assistant.

### Manual installation

```bash
wget -O autopi.zip https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip
gh attestation verify autopi.zip --repo rknightion/autopi-ha
unzip autopi.zip -d /config/custom_components/autopi/
```

See [Installation](https://m7kni.io/autopi-ha/installation/#verify-the-release-archive) for offline bundle (`autopi.zip.intoto.jsonl`) and SHA-256 checksum (`autopi.zip.sha256`) verification commands.

Check that `manifest.json` is in `custom_components/autopi/` in your Home Assistant
configuration directory, then restart Home Assistant.

### Configure in Home Assistant

1. Go to **Settings -> Devices & Services -> Add Integration**.
2. Search for **AutoPi** and enter your AutoPi API key (optional: custom API base URL, default `https://api.autopi.io`).
3. Select the vehicles to monitor.

## What it exposes

| Domain | Coverage |
| --- | --- |
| `device_tracker` | Per-vehicle GPS coordinates, accuracy, and Home Assistant zone tracking |
| `sensor` (OBD-II and engine) | RPM, OBD speed, throttle position, engine load, engine run time, ignition state, coolant/intake/ambient temperature, fuel level/rate, odometer, and DTC counts |
| `sensor` (EV battery and charging) | HV battery state of charge, state of health, pack and cell voltage/temperature, available and max energy, charging state, remaining range, and last charge duration |
| `sensor` (GPS, motion and trips) | Altitude, heading, GPS speed, satellites, precision, X/Y/Z accelerometer, last trip distance, average speed, trip count, and lifetime distance |
| `binary_sensor` | Movement, ignition running, battery charging, charging in progress, and tracker connectivity |
| `event` | Vehicle events, simplified events, OBD DTC events, and RFID events |
| `sensor` (fleet and diagnostics) | Vehicle count, fleet alert count, fleet vehicle summary, geofence and location counts, and coordinator update duration |

See the generated [Entity reference](https://m7kni.io/autopi-ha/entities/) for exact device classes, units, state classes, and field mappings, and [Entity naming](https://m7kni.io/autopi-ha/naming-conventions/) for naming rules.

## Configuration options

After setup, open **Settings -> Devices & Services -> AutoPi -> Configure** to adjust:

- **Update Interval** - How often to poll the AutoPi API, from `1` to `10` minutes (default: `1` minute).
- **Auto-zero Metrics (BETA)** - Automatically zeroes stale motion/engine metrics after 15 minutes without fresh data.
- **Suppress Accelerometer When Stationary** - Stops X/Y/Z acceleration updates while the vehicle is stationary (enabled by default).
- **Auto-discover New Vehicles** - Automatically surfaces newly added vehicles from your AutoPi fleet on the integrations page (enabled by default).
- **Update API Key** - Rotate your AutoPi API token without removing the integration or losing entity history.

See the [Configuration guide](https://m7kni.io/autopi-ha/configuration/) and [API optimisation](https://m7kni.io/autopi-ha/api-optimization/) for tuning API call volume.

## Examples

### Automation example

```yaml
automation:
  - alias: "Low fuel alert"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.my_car_fuel_level_obd
        below: 10
    actions:
      - action: notify.mobile_app
        data:
          title: "Low fuel warning"
          message: "Vehicle fuel level is below 10%."

  - alias: "EV charging complete"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.my_ev_hv_battery_state_of_charge
        above: 80
    actions:
      - action: notify.mobile_app
        data:
          title: "EV charge target reached"
          message: "High-voltage battery state of charge is above 80%."
```

### Dashboard card example

```yaml
type: entities
title: Vehicle status
entities:
  - entity: device_tracker.my_car
    name: Location
  - entity: binary_sensor.my_car_moving
    name: Moving
  - entity: sensor.my_car_gps_speed
    name: Speed
  - entity: sensor.my_car_fuel_level_obd
    name: Fuel level
  - entity: sensor.my_car_last_trip_distance
    name: Last trip
```

## Documentation

Full documentation is hosted at [m7kni.io/autopi-ha](https://m7kni.io/autopi-ha/):

- [Getting started](https://m7kni.io/autopi-ha/getting-started/)
- [Installation](https://m7kni.io/autopi-ha/installation/)
- [Configuration](https://m7kni.io/autopi-ha/configuration/)
- [Entity reference](https://m7kni.io/autopi-ha/entities/)
- [API optimisation](https://m7kni.io/autopi-ha/api-optimization/)
- [Troubleshooting](https://m7kni.io/autopi-ha/troubleshooting/)
- [Security](https://m7kni.io/autopi-ha/security/)
- [When to use this](https://m7kni.io/autopi-ha/comparison/)

## Debugging

Enable debug logging in `configuration.yaml` to inspect API calls, entity creation, and polling intervals (this also enables `aiohttp` logging for the integration):

```yaml
logger:
  default: warning
  logs:
    custom_components.autopi: debug
```

For common authentication, missing-data, and polling issues, see [Troubleshooting](https://m7kni.io/autopi-ha/troubleshooting/).

## Development

Development uses Python `3.14.2` or newer, `uv`, and `just`. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Development guide](.github/development.md) for contributor guidelines.

```bash
git clone https://github.com/rknightion/autopi-ha.git
cd autopi-ha
just setup
just check
```

Run `just --list` to see all formatting, linting, type checking, test, and `docgen` tasks. Hosted CI additionally validates the integration with Home Assistant `hassfest` and HACS validation.

## Licence

Licensed under the Apache License 2.0 - see [LICENSE](LICENSE) for details.

## Disclaimer

This integration is not affiliated with, endorsed by, or sponsored by AutoPi.io ApS. All product and company names are trademarks or registered trademarks of their respective holders.
