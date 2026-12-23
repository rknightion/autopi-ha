---
title: Entity Naming
description: Understand and customize device and entity names created by the AutoPi integration while preserving Home Assistant conventions.
kind: guide
reader: user
---

# Entity Naming

This guide explains how the AutoPi integration names devices and entities and how to change the
names.

## Device names

| AutoPi vehicle has | Device name |
|--------------------|-------------|
| A call name | The call name |
| No call name, a plate | The registration plate |
| Neither | `Vehicle <id>` |

Integration-wide entities belong to a device called `AutoPi Integration`.

## Entity names and IDs

Home Assistant combines the device name with the entity name, then forms the entity ID from the
result. The device tracker takes the device name alone.

| Entity | Entity ID |
|--------|-----------|
| `My Car Status` | `sensor.my_car_status` |
| `My Car GPS Speed` | `sensor.my_car_gps_speed` |
| `My Car Moving` | `binary_sensor.my_car_moving` |
| `My Car` | `device_tracker.my_car` |
| `My Car Events` | `event.my_car_events` |
| `AutoPi Integration Vehicle Count` | `sensor.autopi_integration_vehicle_count` |

The [Entity reference](entities.md) lists the entity names. If two entities would get the same ID,
Home Assistant adds a number.

## Change a name

Open the entity or device in **Settings** → **Devices & Services** and edit its name. Home Assistant
keeps your change. Entity IDs stay as they are unless you change them, and if you do, update the
automations and dashboards that use them.

Renaming a vehicle in AutoPi changes the device name after the next reload. It does not change
existing entity IDs.
