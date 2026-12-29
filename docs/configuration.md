---
title: Configuration
description: Complete configuration guide for the AutoPi Home Assistant integration
kind: reference
reader: operator
---

# Configuration

This page lists the setup fields and options of the AutoPi integration and what each one does.

## Setup fields

| Setting | Required | Description | Default |
|---------|----------|-------------|---------|
| `api_key` (API Key) | Yes | Your AutoPi API token | - |
| `base_url` (API Base URL) | No | AutoPi API endpoint | `https://api.autopi.io` |
| `selected_vehicles` (Vehicles to Monitor) | No | Vehicles to create devices for | All listed vehicles |

The token is tested when you submit it. It is sent as `Authorization: APIToken <key>`.

All listed vehicles are selected by default. If you keep every box checked, only those listed
vehicles are monitored until you add others. Clear the selection during setup to monitor every
vehicle on the account, including vehicles added later. Position and trip entities for a vehicle
added later can appear after an update; its other vehicle entities require the integration to reload. With
**Auto-discover New Vehicles** on, it is also offered as a discovery, and confirming it reloads the
integration. The entry still covers every vehicle.

An entry created with a selection never grows to cover the whole account on its own. See
[Vehicles removed from AutoPi](#vehicles-removed-from-autopi).

### API base URL

The base URL must use HTTPS with a valid multi-label hostname or a globally routable IP address.
Single-label names, hostnames ending in `.localhost`, `.local`, `.localdomain`, `.internal`,
`.home.arpa`, `.lan` or `.home`, and non-public IP addresses are rejected. You can include a port
from `1` to `65535` and a path. The URL cannot contain credentials, a query, a fragment,
backslashes, whitespace within the URL, path parameters, repeated separators within the path or
`.` and `..` path segments. The integration strips surrounding whitespace and trailing slashes.

Before upgrading, check any custom base URL against these requirements. An existing entry with a
rejected URL cannot load or validate a replacement API key. To change the URL, remove the
integration and add it again with a supported endpoint, then restore your options and vehicle
selection. Removing the integration can affect automations and dashboards that use its entities.

## Options

Go to **Settings** → **Devices & Services** → **AutoPi** → **Configure**.

| Setting | Name in the dialog | Default | Values |
|---------|--------------------|---------|--------|
| `polling_interval` | Update Interval | `1` minute | `1` to `10` minutes |
| `update_api_key` | Update API Key | off | on or off |
| `update_vehicles` | Edit Monitored Vehicles | off | on or off |
| `auto_zero_enabled` | Auto-zero Metrics (BETA) | off | on or off |
| `suppress_accel_when_stationary` | Suppress Accelerometer When Stationary | on | on or off |
| `discovery_enabled` | Auto-discover New Vehicles | on | on or off |

If you turn on **Update API Key** or **Edit Monitored Vehicles** and submit, any other option
changes made in the same submission are kept and saved when the flow completes.

Changing the update interval, the API key, or the monitored vehicle selection reloads the
integration. Other option changes apply at the next update.

### Update Interval

One interval covers vehicle, position and trip data. Shorter intervals give fresher data and more
API calls (see [API usage](api-optimization.md)). Total trip distance and average speed are
recalculated when a new trip appears, or after six hours.

### Auto-zero Metrics (BETA)

Shows selected engine, fuel and acceleration metrics as zero when their data is more than 15 minutes
old. See [Auto-Zero Metrics](auto-zero-metrics.md).

### Suppress Accelerometer When Stationary

While the vehicle is detected as stationary, the X, Y and Z acceleration sensors keep their last
value, or show `0` if they have none. A vehicle counts as stationary when the ignition is off or the
engine speed is zero. Otherwise the latest movement event decides, and then the reported speed.

### Auto-discover New Vehicles

A vehicle on your account that is not monitored appears as a discovery on the integrations page.
Confirm it to add it. If you selected no vehicles during setup, only a vehicle that appears after the integration
loaded is offered.

## Vehicles removed from AutoPi

If a vehicle is missing from three consecutive non-empty vehicle lists returned by the API, the
integration removes its device and entities. For an entry with a vehicle selection, it also drops
the vehicle from the selection. Automations and dashboards that use those entities can stop working.
An empty vehicle list is ignored and removes nothing.

If a vehicle is missing from only one or two refreshes and then returns, its device, entities and
selection are kept.

If the last selected vehicle is removed, the entry then monitors no vehicles. It does not fall back
to every vehicle. To add one again, use **Edit Monitored Vehicles** under **Configure** or confirm
its discovery (with **Auto-discover New Vehicles** on, after a restart or reload if it was offered
before).

For an entry that covers every vehicle, check before upgrading that AutoPi lists every vehicle you
expect. When a non-empty API response omits a vehicle, the integration removes its device and
entities, so automations and dashboards that use them can stop working. An empty response leaves
those devices in place. If a removed vehicle returns while Home Assistant is running, the integration
reloads and restores its entities without discovery confirmation, even if the integration was
reloaded while it was absent. If Home Assistant restarted while the vehicle was absent, reload the
integration after it returns, or confirm its discovery if **Auto-discover New Vehicles** is on.

On upgrade, existing selections are preserved automatically. An entry that was already widened to
every vehicle by an earlier release still covers every vehicle. To narrow it, open **Configure** and
turn on **Edit Monitored Vehicles**.

## Reauthentication

If AutoPi rejects the token, Home Assistant asks you for a new one. Your vehicle selection and
options are kept.

## Errors and retries

Server errors (HTTP 500 and above) and connection errors are retried three times, after 1, 2 and 3
seconds. Timeouts and rate limits (HTTP 429) are not retried. The request timeout is 30 seconds. A
failed request is tried again at the next update.

HTTP redirects are not followed. A redirect during setup, reauthentication or API key validation
appears as a connection failure; a redirect during polling fails the request. Use a base URL that
serves the API directly.

If an optional endpoint returns HTTP 404, the integration stops calling it until it is reloaded,
and may not create the entities that depend on it.

## Debug logging

```yaml
logger:
  default: info
  logs:
    custom_components.autopi: debug
```

Debug logs contain vehicle data. Read [Security](security.md#logging) before sharing them.
