"""Constants for the AutoPi integration."""

from __future__ import annotations

import logging
from typing import Final

from homeassistant.const import Platform
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

DOMAIN: Final = "autopi"
RELOAD_SUPPRESS_LISTENER_KEY: HassKey[set[str]] = HassKey("autopi_reload_suppress_listener")

CONF_API_KEY: Final = "api_key"
CONF_BASE_URL: Final = "base_url"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_SELECTED_VEHICLES: Final = "selected_vehicles"

# Update interval configuration keys
CONF_UPDATE_INTERVAL_FAST: Final = "update_interval_fast"

# Feature configuration
CONF_AUTO_ZERO_ENABLED: Final = "auto_zero_enabled"
CONF_DISCOVERY_ENABLED: Final = "discovery_enabled"
CONF_SUPPRESS_ACCEL_WHEN_STATIONARY: Final = "suppress_accel_when_stationary"

DEFAULT_NAME: Final = "AutoPi"
DEFAULT_BASE_URL: Final = "https://api.autopi.io"
# The web app each Home Assistant device links to.
CONFIGURATION_URL: Final = "https://my.autopi.io"
DEFAULT_SCAN_INTERVAL_MINUTES: Final = 5

# Default: suppress accelerometer updates when vehicle is stationary
DEFAULT_SUPPRESS_ACCEL_WHEN_STATIONARY: Final = True

# Default update intervals (in minutes)
DEFAULT_UPDATE_INTERVAL_FAST_MINUTES: Final = 1

MIN_SCAN_INTERVAL_MINUTES: Final = 1
MAX_SCAN_INTERVAL_MINUTES: Final = 10

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
]

# Future platforms to be implemented:
# (add new platforms here as support expands)

USER_AGENT: Final = f"HomeAssistant-AutoPi/{_LOGGER.name}"

VEHICLE_PROFILE_ENDPOINT: Final = "/vehicle/v2/profile"
DATA_FIELDS_ENDPOINT: Final = "/logbook/storage/data_fields/"
TRIPS_ENDPOINT: Final = "/logbook/v2/trips/"
ALERTS_ENDPOINT: Final = "/logbook/fleet_summary/alerts/"
EVENTS_ENDPOINT: Final = "/logbook/events/"
RECENT_STATS_ENDPOINT: Final = "/logbook/v2/recent_stats/"
MOST_RECENT_POSITIONS_ENDPOINT: Final = "/logbook/v2/most_recent_positions/"
CHARGING_SESSIONS_ENDPOINT: Final = "/logbook/charging_sessions/"
FLEET_ALERTS_SUMMARY_ENDPOINT: Final = "/fleet/alerts/summary/"
FLEET_ALERTS_ENDPOINT: Final = "/fleet/alerts/"
DIAGNOSTICS_ENDPOINT: Final = "/logbook/diagnostics/"
OBD_DTCS_ENDPOINT: Final = "/obd/dtcs/"
GEOFENCE_SUMMARY_ENDPOINT_TEMPLATE: Final = "/fleet/vehicles/{vehicle_id}/geofence_summary/"
FLEET_VEHICLE_SUMMARY_ENDPOINT: Final = "/logbook/fleet_summary/vehicles/"
EVENTS_HISTOGRAM_ENDPOINT: Final = "/logbook/events_histogram/"
SIMPLIFIED_EVENTS_ENDPOINT: Final = "/logbook/simplified_events/"
RFID_EVENTS_ENDPOINT: Final = "/rfid_events/"

MANUFACTURER: Final = "AutoPi"

# Data field timeout - how long to show stale data before marking unavailable
DATA_FIELD_TIMEOUT_MINUTES: Final = 30
