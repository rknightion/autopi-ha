---
title: Getting Started
description: Install the AutoPi Home Assistant integration, configure API credentials, add a vehicle, and verify its entities.
kind: guide
reader: operator
---

# Getting Started

This guide takes you from an AutoPi account to working entities in Home Assistant.

## Prerequisites

- An AutoPi account at [my.autopi.io](https://my.autopi.io) with at least one vehicle
- An AutoPi API token that can read your vehicles
- A supported Home Assistant version (see [system requirements](installation.md#system-requirements))
  with internet access

## Step 1: Get an API token

1. Log in to [my.autopi.io](https://my.autopi.io).
2. Go to **Account Settings** → **API Tokens** and create a token with read access.
3. Copy the token and store it safely.

!!! warning "Token security"
    The token gives access to your vehicle data. Never share it or post it in an issue.

## Step 2: Install the integration

Follow the [Marketplace installation](installation.md#marketplace-installation) or
[manual installation](installation.md#manual-installation) steps.

## Step 3: Add the integration

1. If setup did not open automatically, go to **Settings > Devices & services > Add integration**
   and search for **AutoPi**.
2. Enter your **API Key**. Keep the default **API Base URL**, `https://api.autopi.io`, unless you
   have a different endpoint. The URL cannot be changed later from the options.
3. Select the vehicles to monitor and submit. To include vehicles added later, see
   [vehicle selection](configuration.md#setup-fields).

## Step 4: Set the options

Select **Configure** on the integration to change the update interval and other options. See
[Configuration](configuration.md#options).

## Step 5: Check the result

Each selected vehicle is a device, named after its AutoPi call name, or its registration plate if it
has no call name. For a vehicle called "My Car" you see entity IDs such as:

- `device_tracker.my_car`
- `sensor.my_car_status`
- `sensor.my_car_gps_speed`
- `binary_sensor.my_car_moving`

The "AutoPi Integration" device has entities such as
`sensor.autopi_integration_vehicle_count` and `sensor.autopi_integration_update_duration`.

Sensors for telemetry appear only for the fields a vehicle reports. If something is missing or
setup fails, see [Troubleshooting](troubleshooting.md).

## Next steps

- [Configuration](configuration.md)
- [Entity reference](entities.md)
- [API usage](api-optimization.md)
- [Vehicle data](vehicle-data.md)
- [Security](security.md)
