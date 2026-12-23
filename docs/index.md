---
title: AutoPi Home Assistant Integration
description: Monitor and track your vehicles with AutoPi cloud platform integration for Home Assistant
image: assets/social-card.png
---

# AutoPi Home Assistant Integration

The AutoPi Home Assistant integration polls the AutoPi cloud API and shows your vehicles in Home
Assistant: location, telemetry, trips, alerts and events. It reads data only and needs an internet
connection.

## Quickstart

Install through HACS, then add the integration:

1. Open **HACS** in Home Assistant, go to **Integrations**, search for **AutoPi**
   and install it. Restart Home Assistant.
2. Get an API token from [AutoPi Cloud](https://my.autopi.io) under **Account Settings** →
   **API Tokens**.
3. In Home Assistant go to **Settings → Devices & Services → Add Integration**,
   search for **AutoPi**, and enter the token.
4. Select your vehicles. All of them are selected to start with.

HACS enforces the [minimum Home Assistant version](installation.md#system-requirements).

## What you get

Each vehicle is a device. Depending on what the vehicle and your account report, it has:

- A device tracker with GPS location
- GPS sensors: latitude, longitude, altitude, course, speed, satellites and precision
- OBD-II, battery, fuel, odometer, temperature and accelerometer sensors
- Trip sensors: trip count, last trip distance, total distance and average speed
- Alert, diagnostic trouble code, geofence, charging and driving event sensors
- Binary sensors for movement, ignition, charging and tracker connectivity
- Event entities for vehicle, simplified, DTC and RFID events

One "AutoPi Integration" device holds the vehicle count, fleet and update duration sensors. The
[Entity reference](entities.md) lists every entity.

## Next steps

- [Getting started](getting-started.md)
- [Installation](installation.md)
- [Configuration](configuration.md)
- [Development](https://github.com/rknightion/autopi-ha/blob/main/.github/development.md)
- [Report a bug or request a feature](https://github.com/rknightion/autopi-ha/issues)
