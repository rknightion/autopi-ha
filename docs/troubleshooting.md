---
title: Troubleshooting
description: Diagnosing config flow failures, auth errors, missing entities, stale data, and Auto-Zero problems in the AutoPi integration
kind: guide
reader: operator
---

# Troubleshooting

If nothing here matches what you are seeing, check the [FAQ](faq.md), search
[existing GitHub issues](https://github.com/rknightion/autopi-ha/issues), or
[file a bug report](https://github.com/rknightion/autopi-ha/issues/new) with your Home Assistant
version, the integration version, and a redacted diagnostics download (see
[Downloading diagnostics](#downloading-diagnostics) below). If you still need request-level detail,
see [Reading the logs](#reading-the-logs).

## Setup and config flow

### "Failed to connect to the AutoPi API"

The validation test failed to reach the AutoPi API, timed out, or received an HTTP redirect.

1. Confirm Home Assistant has outbound internet access - the integration is `cloud_polling`; it has
   no local mode and cannot work offline.
2. If you changed the **API Base URL** during setup, check it is correct. The default is
   `https://api.autopi.io`.
3. Check that the endpoint serves the API directly, without a redirect. See
   [Errors and retries](configuration.md#errors-and-retries).
4. Retry. A short AutoPi outage can cause the same error.

### "API base URL must be a valid public HTTPS URL"

The configured URL failed validation. Check the [API base URL requirements](configuration.md#api-base-url)
and enter a supported URL. If this appears during reauthentication or an API key update, follow the
upgrade instructions on that page to replace the stored URL.

### "Invalid AutoPi API key"

The validation test received a `401` from the AutoPi API.

1. Regenerate the token at [my.autopi.io](https://my.autopi.io) under **Account Settings** →
   **API Tokens** and paste the new value in exactly - no surrounding whitespace.
2. Confirm the token hasn't expired or been revoked from the AutoPi dashboard.

### "Your AutoPi API key lacks permission to read vehicles"

The validation test received a `403` from the AutoPi API, meaning the key authenticated but was
refused access to the vehicle profile endpoint.

1. Open [my.autopi.io](https://my.autopi.io) under **Account Settings** → **API Tokens**.
2. Confirm the token has vehicle read permissions enabled, or generate a new token with the
   required access.

### "AutoPi API rate limit exceeded"

The validation test received a `429` from the AutoPi API. Wait a few minutes before retrying setup,
reauthentication, or an API key update.

### "The AutoPi API returned a server error"

The validation test received an HTTP `5xx` response from the AutoPi API. Wait a few minutes and try
again, or check the AutoPi service status.

### "No vehicles found in your AutoPi account"

The API key is valid but the vehicle profile endpoint returned no vehicles, so the config flow
aborts rather than creating an entry with nothing to monitor.

1. Check the vehicle is actually registered and visible in the AutoPi dashboard.
2. Check the token's permissions include vehicle read access - a token scoped away from vehicles
   authenticates fine but sees nothing.

### "Unexpected error while contacting the AutoPi API"

Any other failure gives this error, including an unexpected `4xx` HTTP status (other than `401`,
`403`, or `429`) or an unhandled client exception. Enable [debug logging](#reading-the-logs) and
retry - the status code or traceback in the log shows the actual cause.

## Authentication during normal operation

### Integration prompts for reauthentication

When a request gets a `401` after setup, the coordinator logs `Authentication failed: Invalid API
key` and Home Assistant raises a reauth flow rather than silently failing. This means the token
was revoked, expired, or regenerated in the AutoPi dashboard after setup.

1. Follow the reauth prompt under **Settings → Devices & Services** and paste a fresh token.
2. Vehicle selection and all other options are preserved across reauth - you are only replacing
   the key.

### "Integration stops updating after some time"

Usually one of:

1. **Token expired or was regenerated** - triggers the reauth flow above; check for a reauth
   notification before assuming something else is wrong.
2. **AutoPi API unreachable** - check Home Assistant's outbound connectivity and the AutoPi service
   status.
3. Check the Home Assistant log for warnings and errors from `custom_components.autopi`.

## Entities missing or unavailable

### "This vehicle discovery has expired"

The discovery no longer identifies an existing AutoPi configuration entry. If you removed the
integration, add it again using [Getting started](getting-started.md#step-3-add-the-integration).
Otherwise, reload the integration so it can find the vehicle again.

### A vehicle never appeared during setup

Vehicle selection only lists vehicles the AutoPi API returned for that account. If a vehicle is
missing from the selection list:

- Confirm it's registered and online in the AutoPi dashboard.
- Confirm the API token has vehicle read access.

### Entities show "unavailable"

Check for:

- A telemetry field that has stopped arriving. Its sensor keeps the last value for up to 30 minutes
  after that value was updated.
- A failed update. Look for errors from `custom_components.autopi` in the log.
- A pending reauth (see above) - a stale token makes every entity unavailable at once, not just
  one vehicle's.

### Only some data field sensors exist for a vehicle

Data field sensors (see [Entity Reference](entities.md)) are created dynamically from the
telemetry fields a vehicle actually reports. A vehicle without OBD wiring for a given PID, or an EV
without HV battery telemetry, simply never creates the corresponding sensor - this is expected, not
a bug.

If position or trip entities are missing after setup, check the Home Assistant log for update
failures. They can appear after a successful update without reloading the integration. See
[Vehicle data](vehicle-data.md#availability).

### GPS coordinates or speed look noisy while parked

GPS has inherent jitter and can report small non-zero speeds (0.1-0.5 m/s) or drifting
latitude/longitude while stationary. Use a threshold above the noise floor in automations rather
than treating any non-zero value as movement. **Accelerometer X/Y/Z** sensors specifically have a
**Suppress Accelerometer When Stationary** option (enabled by default) that stops updating those
three sensors while the vehicle is detected as stationary, to prevent this jitter from triggering
automations.

## Stale or zeroed values

This integration's data is a snapshot from the last successful poll, not a push feed - "stale"
means the `last_seen` age on the underlying telemetry field is old, and "zeroed" is a specific
optional behavior layered on top of that. Two different pages own the mechanics in detail:

- [Auto-Zero Metrics (BETA)](auto-zero-metrics.md) - what gets zeroed, when, and why.
- [Auto-Zero Debug Logging](debug-auto-zero.md) - the log tags to read when auto-zero isn't doing
  what you expect.

Quick triage before diving into those pages:

### A metric reads 0 unexpectedly

1. Check whether **Auto-zero Metrics (BETA)** is enabled in the integration options. If it's off,
   a sensor reading exactly 0 is real vehicle data, not auto-zero - go check the vehicle/AutoPi
   dashboard instead.
2. If it's on, only the metrics listed in [Auto-Zero Metrics](auto-zero-metrics.md#affected-metrics)
   are eligible - engine OBD metrics, GPS-calculated fuel used, and the X/Y/Z accelerometer axes.
   Anything else reading 0 is not an auto-zero effect.
3. The threshold is fixed at 15 minutes and is not configurable. If the metric's `last_seen` is
   older than that, zeroing is expected behavior, not a fault.

### A metric won't zero even though the vehicle has been off for a while

1. Confirm auto-zero is enabled and the metric is in the affected list (above).
2. Check the **Update Interval**. A longer interval means stale data is noticed later.
3. Enable debug logging and look for `[AUTO-ZERO EVAL]` entries, which log the data age against the
   15-minute threshold directly - see [Auto-Zero Debug Logging](debug-auto-zero.md).

### A metric zeroes right after a Home Assistant restart even though it was fine before

Look for `RESTORED` or `SKIPPED` in the log to see whether the auto-zero manager loaded the stored
status. Stale data received after the restart can be zeroed again. See
[State persistence](auto-zero-metrics.md#state-persistence) for how sensor states are restored.

## Polling interval and rate limits

### Options won't save / "Update Interval" rejected

The **Update Interval** option only accepts 1-10 minutes. Values outside that range fail
validation in the options flow.

### Rate limited by the AutoPi API

A `429` from the AutoPi API is not retried. It is logged as `Rate limit exceeded` and the request
is tried again at the next update. If it happens often:

1. Raise the **Update Interval**.
2. Check the log for other failures, such as authentication or connectivity errors.
3. Note the trade-off with [Auto-Zero Metrics](auto-zero-metrics.md): a short interval is what
   auto-zero needs, and is also what drives up call volume - see
   [API Optimization](api-optimization.md) for the interval trade-offs.

## Downloading diagnostics

Download the integration's redacted diagnostics JSON before turning on manual debug logging - it
captures support state from memory without making AutoPi API calls or exposing location data.

1. In Home Assistant, go to **Settings → Devices & Services** and select **AutoPi**.
2. Open the menu on the integration entry and select **Download diagnostics**.

The downloaded file includes allowlisted integration options, polling health per coordinator (such
as update intervals, last update success, API call counts, and failure counts), disabled optional
endpoint keys, vehicle and device counts, and reported telemetry field names with value types and
sensor-mapping flags. It omits your API token, custom base URL, vehicle IDs, device UUIDs, VINs,
licence plates, GPS coordinates, addresses, emails, and raw sensor values.

Use this file first when reporting missing sensors, unsupported endpoints, or polling failures.
Only enable manual debug logging below when you need request paths or live tracebacks that the
summary does not show.

## Reading the logs

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.autopi: debug
    custom_components.autopi.coordinator: debug
    custom_components.autopi.client: debug
```

The API client logs each request's path and response status, and leaves the token and vehicle and
device IDs out. Other parts of the integration still log vehicle IDs and sensor values, so debug
logs contain vehicle data, including GPS coordinates. See
[Security](security.md#logging) before sharing debug logs publicly.
