---
title: Security
description: What the AutoPi integration can access, where it sends data, what it logs, and how to report a vulnerability
kind: explanation
reader: operator
---

# Security

This page covers the credentials the integration needs, where they're stored, what leaves your
Home Assistant instance, what ends up in the log, and how to report a security issue.

## Credentials and their scope

The integration authenticates to the AutoPi API with a single **API token**, generated at
[my.autopi.io](https://my.autopi.io) under **Account Settings → API Tokens** and entered during
setup (or during reauth, if it's later revoked or rotated). It's sent on every request as an
`Authorization: APIToken <key>` header.

The token's actual scope is whatever permissions you grant it in the AutoPi dashboard when you
create it - the integration doesn't request or enforce a narrower scope itself. Use a token scoped
to read access only; there's no functional reason to grant it more, since the integration
never writes anything back (see [Read-only operation](#read-only-operation) below).

If you monitor multiple AutoPi accounts, each config entry needs its own token - one integration
instance is scoped to one account.

## Where the token is stored

The token is stored in Home Assistant's normal config entry storage
(`.storage/core.config_entries`), the same mechanism every other integration's credentials use.
The file is not encrypted. The token is not handled any differently by this integration - protecting it is a matter of protecting
your Home Assistant instance and its `.storage` directory generally (file permissions, backup
encryption, who has shell/API access to the host).

## What leaves your Home Assistant instance

The integration is `cloud_polling` - it has no local mode. Every update makes HTTPS requests to
the AutoPi API, `https://api.autopi.io` by default or a custom **Base URL** if you set one during
setup. That's the only third party in the picture: the requests carry your API token and fetch
vehicle profile, position, telemetry, trip, alert, event, geofence, charging, diagnostic, DTC and
RFID data. Nothing is sent to any other service.

## Read-only operation

Every request the integration makes to the AutoPi API is an HTTP `GET`. There is no code path that
issues a `POST`, `PUT`, `PATCH`, or `DELETE` against the AutoPi API, so the integration cannot
change vehicle configuration, send commands to the device, or modify anything in your AutoPi
account - it can only read data. This is a property of the client code, not just documentation
intent.

## Logging

At the default log level, the log already contains the Base URL and vehicle names and IDs in the
startup summary. For most HTTP errors, the connection test logs the status and response length
instead of the response body.
The startup summary reports `selected_vehicles=all` for an entry covering every vehicle and
`selected_vehicles=none` when its selected list has become empty. Many other warnings and errors
name a vehicle by its AutoPi name, its licence plate when it has no name, or `without a name` when
it has neither. Error messages and tracebacks can also contain sensitive data, so review logs before
sharing them.

Debug logging is opt-in (see [Troubleshooting](troubleshooting.md#reading-the-logs)) and verbose.
It contains:

- Each API request's method, path and response status. The path has numeric IDs masked.
- Request parameters, with `api_key`, `token` and vehicle and device IDs removed.
- For server errors and most client errors, the status and the size of the response body. The
  client does not log the response body.
- Messages from the rest of the integration, which do include vehicle IDs.
- Auto-Zero specific logs (see [Auto-Zero Debug Logging](debug-auto-zero.md)) that include vehicle
  IDs and sensor values - for example an `Engine RPM for vehicle 123` line - and, for position
  sensors, that means **actual GPS coordinates and other vehicle telemetry appear in the log** at
  debug level while it's enabled.

The API token is not deliberately logged, but sensor values, including location, are. Treat debug
logs as containing vehicle location data: do not leave debug logging on permanently, and redact
vehicle IDs and coordinates before pasting logs into a public GitHub issue.

## Events in Home Assistant

Trip events carry coordinates and addresses, and RFID events carry the token and user email
address. Anything that listens to the Home Assistant event bus can read them.

## Reporting a vulnerability

Do not open a public issue. Use **Report a vulnerability** on the repository's **Security** tab, so
the report is not visible before there is a fix.
