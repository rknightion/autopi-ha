---
title: FAQ
description: Frequently asked questions about the AutoPi Home Assistant integration
kind: reference
reader: user
---

# Frequently Asked Questions

This page answers common questions about the AutoPi Home Assistant integration.

## Setup

### How do I install it?

Use the [Marketplace](installation.md#marketplace-installation) or
[install AutoPi manually](installation.md#manual-installation).

### Where do I get an API token?

Log in to [my.autopi.io](https://my.autopi.io), go to **Account Settings** → **API Tokens** and
create a token with read access.

### Can I use more than one AutoPi account?

Yes. Add the integration once for each account, with that account's token.

### How many vehicles can I monitor?

The integration sets no limit. Each vehicle adds API calls (see [API usage](api-optimization.md)).

### Can vehicles have different update intervals?

No. One interval applies to everything in an integration entry.

## Data

### What entities does a vehicle get?

That depends on what the vehicle and account report. See the [Entity reference](entities.md).

### Why is a sensor missing?

Telemetry and trip sensors depend on the data AutoPi reports. See [Vehicle data](vehicle-data.md)
for when they appear. Some entities are not created if AutoPi returns HTTP 404 for their endpoint.

### Does it support OBD-II data and trips?

Yes. OBD-II fields become sensors when the vehicle reports them, and vehicles with trips get trip
sensors.

### Does it work while the vehicle is parked?

The integration reads what AutoPi holds. How often a parked vehicle reports depends on the AutoPi
device and its settings.

### Why does a parked car show a small speed?

GPS readings vary when a vehicle is still. Use a threshold in automations.

## Limits

### Can I control my vehicle?

No. The integration only reads data.

### Does it work without the internet?

No. It reads from the AutoPi cloud API.

### I get rate limit errors

Raise the update interval. See [Rate limits](api-optimization.md#rate-limits).

## Privacy

### What is stored?

The API token and settings are in Home Assistant's config entry storage, which is not encrypted by
the integration. Entity states, including location, plate and VIN, go to the recorder. See
[Security](security.md).

### Can I keep location out of history?

Yes. Exclude the location entities in the recorder:

```yaml
recorder:
  exclude:
    entities:
      - device_tracker.my_car
      - sensor.my_car_gps_latitude
      - sensor.my_car_gps_longitude
```

Trip sensors also carry start and end locations in their attributes.

## Help

Search or open an issue on [GitHub](https://github.com/rknightion/autopi-ha/issues) with your Home
Assistant version, the integration version, the steps to reproduce and the relevant log lines. See
[Troubleshooting](troubleshooting.md#reading-the-logs) for debug logging.
