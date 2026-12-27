---
title: Vehicle Data
description: Understanding vehicle data, attributes, and sensor readings from AutoPi devices
kind: explanation
reader: user
---

# Vehicle Data

This page explains the data behind the AutoPi entities and when it is available. The
[Entity reference](entities.md) lists every entity, unit and field ID.

## Vehicle attributes

Vehicle entities carry these attributes, taken from the AutoPi vehicle profile:

| Attribute | Description |
|-----------|-------------|
| `vehicle_id` | AutoPi vehicle ID |
| `license_plate` | Registration plate |
| `vin` | Vehicle Identification Number |
| `year` | Manufacturing year |
| `type` | Vehicle type as AutoPi classifies it |
| `battery_voltage` | Nominal battery voltage |
| `make_id` | AutoPi make identifier |
| `model_id` | AutoPi model identifier |
| `devices` | IDs of the AutoPi devices on the vehicle |

!!! warning "Personal data"
    These attributes include the plate and VIN, and Home Assistant records them with the state.

## Telemetry sensors

A telemetry sensor is created when a vehicle reports a supported field, including fields first
reported after the integration loads. If a vehicle has several devices and they report the same
field, one value wins.

AutoPi returns no unit with a value, so the units in the entity reference are the integration's
interpretation of each field. Check them against your vehicle.

## Position

The device tracker and GPS sensors come from the `track.pos.*` fields. If a vehicle has no location
field, the tracker uses the most recent position AutoPi holds for its device.

The tracker's accuracy is estimated from the satellite count:

| Satellites | Accuracy in metres |
|------------|--------------------|
| Fewer than 4 | 100 |
| 4 | 30 |
| 5 | 20 |
| 6 | 15 |
| 7 | 11 |
| 8 or 9 | 8 |
| 10 or 11 | 5 |
| 12 or more | 3 |

GPS can report small speeds while a vehicle is parked. Use a threshold in automations.

## Movement and connectivity

- **Moving** follows the latest movement event from the last day. Without one, any speed above zero
  counts as moving.
- **Tracker Online** is on if the last communication is within twice the update interval, or five
  minutes if that is longer.

## Trips

Trip sensors are created once AutoPi reports at least one trip for the vehicle, including after the
integration loads. Total distance and average speed are calculated over all trips.

## Diagnostic trouble codes

The vehicle DTC Count sensor uses the number of codes returned by the vehicle's DTC endpoint,
including zero when the list is empty. If that endpoint is unsupported or a request fails, the
integration uses the diagnostics count from the vehicle's first device when available. A successful
DTC request restores the DTC list as the source of the count.

The diagnostics fallback does not supply the Last DTC sensor or DTC events. After a temporary DTC
request failure, the last code and its attributes can still come from an earlier DTC response.

## Availability

- If the initial position or trip update fails, the integration can still load its other entities.
  Position and trip entities appear after a successful update supplies their data, without a reload.
- Entities become unavailable when the update they depend on fails or their vehicle is absent from
  the update. A missing vehicle's device and entities can also be removed; see
  [Vehicles removed from AutoPi](configuration.md#vehicles-removed-from-autopi).
- The vehicle Events entity also requires at least one device linked to the vehicle.
- A telemetry sensor whose field stops arriving keeps its last value for up to 30 minutes after
  that value was updated, then becomes unavailable. An auto-zero sensor follows the same rule.

## Home Assistant events

The integration fires these on the event bus:

| Event | Fired for |
|-------|-----------|
| `autopi_trip_completed` | A new latest trip |
| `autopi_fleet_alert` | A new fleet alert |
| `autopi_device_event` | A new device event |
| `autopi_simplified_event` | A new simplified event |
| `autopi_dtc_event` | A new diagnostic trouble code |
| `autopi_rfid_event` | A new RFID scan |

The vehicle Events entity filters device events using the vehicle's current linked devices. Its
`recent_events` attribute also uses the current device list.

Trip events include start and end coordinates and addresses. RFID events include the token and
user email address.

## Automation example

```yaml
automation:
  - alias: "Car arrived home"
    triggers:
      - trigger: zone
        entity_id: device_tracker.my_car
        zone: zone.home
        event: enter
    actions:
      - action: notify.mobile_app_your_phone
        data:
          message: "The car is home."
```

History comes from the Home Assistant recorder. Exclude location entities there if you do not want
a location history.
