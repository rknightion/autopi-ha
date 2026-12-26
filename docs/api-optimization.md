---
title: API Optimization
description: Reduce AutoPi API calls and costs by tuning polling, caching, entity selection, and update behavior in Home Assistant.
kind: guide
reader: operator
---

# API Optimization

This guide explains how many AutoPi API calls the integration makes and how to reduce them.

## Calls per update

Vehicle, position and trip data are all polled at the **Update Interval**, `1` to `10` minutes,
default `1`.

| Scope | Calls on each update |
|-------|----------------------|
| Account | Vehicle profiles, fleet alerts, fleet vehicle summary, RFID events, most recent positions (5) |
| Each vehicle | Vehicle alerts, charging sessions, DTCs, geofence summary, simplified events, latest trip (6) |
| Each vehicle with a device | Harsh event histogram, speeding event histogram (2) |
| Each device | Device events, data fields, recent stats (3) |

For one vehicle with one device that is 16 calls per update, or about 23,000 a day at the default
interval. Three such vehicles make 38 calls per update, or about 54,700 a day. At 10 minutes,
divide those figures by ten.

Additions and reductions:

- Diagnostics adds one call per vehicle with a device only when its DTC endpoint is unsupported or fails.

- Total trip distance reads every trip, 500 per call, when a new trip appears or after six hours.
- When the trip endpoint is supported, the integration checks every monitored vehicle for trips,
  even if it had none at setup. See [Vehicle data](vehicle-data.md#trips) for when trip sensors appear.
- Retries add calls (see [Errors and retries](configuration.md#errors-and-retries)).
- An endpoint that returns HTTP 404 is not called again until the integration reloads.

## Reduce the calls

1. Raise the **Update Interval** under **Configure**. This has the largest effect.
2. Monitor fewer vehicles. The selection is made during setup, and vehicles can be added later
   through discovery.

Each vehicle is queried separately, so more vehicles mean more calls. Disabling entities does not
reliably stop the requests behind them.

## Rate limits

An HTTP 429 response is not retried. The integration logs `Rate limit exceeded` and tries again at
the next update. It does not read the `Retry-After` header. If you see this often, raise the
interval.

## Watch the integration

`sensor.autopi_integration_update_duration` shows the average duration of the last vehicle,
position and trip updates, in seconds. Failed calls appear as warnings or errors in the Home
Assistant log. See [Troubleshooting](troubleshooting.md#reading-the-logs).
