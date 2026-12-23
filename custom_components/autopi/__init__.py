"""The AutoPi integration for Home Assistant."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import UpdateFailed

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .types import AutoPiVehicle

from .auto_zero import get_auto_zero_manager
from .const import (
    CONF_AUTO_ZERO_ENABLED,
    CONF_BASE_URL,
    CONF_DISCOVERY_ENABLED,
    CONF_SCAN_INTERVAL,
    CONF_SELECTED_VEHICLES,
    CONF_UPDATE_INTERVAL_FAST,
    DEFAULT_BASE_URL,
    DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import (
    AutoPiDataUpdateCoordinator,
    AutoPiPositionCoordinator,
    AutoPiTripCoordinator,
)

_LOGGER = logging.getLogger(__name__)


# Suppress verbose logging from third-party libraries
def _setup_logging() -> None:
    """Configure logging to suppress verbose third-party output."""
    third_party_loggers = [
        "aiohttp",
    ]

    if _LOGGER.getEffectiveLevel() > logging.DEBUG:
        for logger_name in third_party_loggers:
            logger = logging.getLogger(logger_name)
            logger.setLevel(logging.ERROR)
            logger.propagate = False

    _LOGGER.debug("Configured logging for %d third-party libraries", len(third_party_loggers))


# Initialize logging configuration
_setup_logging()


def _format_vehicle_summary(vehicles: list[AutoPiVehicle], limit: int = 10) -> str:
    """Format vehicle summaries for concise logging."""
    if not vehicles:
        return "none"

    entries = []
    for vehicle in vehicles[:limit]:
        name = vehicle.name or "Unknown"
        entries.append(f"{name} (id={vehicle.id})")

    summary = ", ".join(entries)
    remaining = len(vehicles) - limit
    if remaining > 0:
        summary = f"{summary}, and {remaining} more"

    return summary


def _format_selected_vehicle_summary(
    selected_vehicle_ids: list[str] | None, limit: int = 10
) -> str:
    """Format selected vehicle IDs for concise logging."""
    if selected_vehicle_ids is None:
        return "all"
    if not selected_vehicle_ids:
        return "none"

    normalized_ids = [str(vehicle_id) for vehicle_id in selected_vehicle_ids]
    summary = ", ".join(normalized_ids[:limit])
    remaining = len(normalized_ids) - limit
    if remaining > 0:
        summary = f"{summary}, and {remaining} more"

    return f"{len(normalized_ids)} ({summary})"


def _format_unsupported_endpoints_summary(
    coordinators: list[AutoPiDataUpdateCoordinator],
    vehicles_by_id: dict[str, AutoPiVehicle],
) -> str | None:
    """Format unsupported endpoint summary across coordinators."""
    unsupported_global: set[str] = set()
    unsupported_per_vehicle: dict[str, set[str]] = {}

    for coordinator in coordinators:
        if coordinator is None:
            continue
        global_endpoints, per_vehicle = coordinator.get_unsupported_endpoints()
        unsupported_global.update(global_endpoints)
        for vehicle_id, vehicle_endpoints in per_vehicle.items():
            unsupported_per_vehicle.setdefault(vehicle_id, set()).update(vehicle_endpoints)

    if not unsupported_global and not unsupported_per_vehicle:
        return None

    parts: list[str] = []
    if unsupported_global:
        parts.append(f"global=[{', '.join(sorted(unsupported_global))}]")

    if unsupported_per_vehicle:
        vehicle_parts: list[str] = []
        for vehicle_id in sorted(unsupported_per_vehicle):
            vehicle = vehicles_by_id.get(vehicle_id)
            if vehicle:
                vehicle_label = f"{vehicle.name or 'Unknown'} (id={vehicle.id})"
            else:
                vehicle_label = f"id={vehicle_id}"
            endpoint_list = ", ".join(sorted(unsupported_per_vehicle[vehicle_id]))
            vehicle_parts.append(f"{vehicle_label}: {endpoint_list}")
        parts.append(f"per_vehicle=[{'; '.join(vehicle_parts)}]")

    return "; ".join(parts)


def _log_startup_summary(
    entry: ConfigEntry,
    coordinator: AutoPiDataUpdateCoordinator,
    coordinators: list[AutoPiDataUpdateCoordinator],
) -> None:
    """Log a one-time startup summary at info level."""
    options = entry.options
    data = entry.data

    update_interval = options.get(CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES)
    discovery_enabled = options.get(CONF_DISCOVERY_ENABLED, True)
    auto_zero_enabled = options.get(CONF_AUTO_ZERO_ENABLED, False)
    base_url = data.get(CONF_BASE_URL, DEFAULT_BASE_URL)
    scan_interval = data.get(CONF_SCAN_INTERVAL)
    selected_summary = _format_selected_vehicle_summary(data.get(CONF_SELECTED_VEHICLES))
    platforms = ", ".join(platform.value for platform in PLATFORMS)

    scan_interval_info = f"{scan_interval} min" if scan_interval is not None else "default"

    _LOGGER.info(
        "AutoPi startup: entry_id=%s, base_url=%s, update_interval=%s min, scan_interval=%s, discovery=%s, auto_zero=%s, selected_vehicles=%s, platforms=%s",
        entry.entry_id,
        base_url,
        update_interval,
        scan_interval_info,
        discovery_enabled,
        auto_zero_enabled,
        selected_summary,
        platforms,
    )

    vehicles = coordinator.all_vehicles or []
    total_devices = sum(len(vehicle.devices) for vehicle in vehicles)
    selected_count = coordinator.get_vehicle_count()

    _LOGGER.info(
        "AutoPi discovery: vehicles=%d (selected=%d), devices=%d, list=%s",
        len(vehicles),
        selected_count,
        total_devices,
        _format_vehicle_summary(vehicles),
    )

    unsupported_summary = _format_unsupported_endpoints_summary(
        coordinators,
        coordinator.data or {},
    )
    if unsupported_summary:
        _LOGGER.info(
            "AutoPi optional endpoints unavailable (disabled): %s",
            unsupported_summary,
        )


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an entry written by an earlier release.

    Before 1.2 an empty vehicle selection meant every vehicle. That is now a
    missing selection, and an empty one means none.
    """
    if entry.version > 1:
        return False

    if entry.minor_version < 2:
        data = {**entry.data}
        if not data.get(CONF_SELECTED_VEHICLES):
            data.pop(CONF_SELECTED_VEHICLES, None)
        hass.config_entries.async_update_entry(entry, data=data, minor_version=2)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up AutoPi from a config entry.

    Args:
        hass: Home Assistant instance
        entry: Configuration entry to set up

    Returns:
        bool: True if setup successful

    Raises:
        ConfigEntryNotReady: If unable to connect to AutoPi API
    """
    _LOGGER.debug("Setting up AutoPi integration (entry_id: %s)", entry.entry_id)

    _LOGGER.debug(
        "Integration setup started - Entry ID: %s, Title: %s, Domain: %s",
        entry.entry_id,
        entry.title,
        entry.domain,
    )

    # Create coordinators dictionary
    coordinators = {}

    # Create the base coordinator for vehicle data
    _LOGGER.debug("Creating base vehicle data coordinator")
    coordinator = AutoPiDataUpdateCoordinator(hass, entry)
    coordinators["base"] = coordinator

    # Perform initial data fetch
    try:
        _LOGGER.debug("Performing initial data fetch for base vehicle data")
        await coordinator.async_config_entry_first_refresh()
        _LOGGER.debug(
            "Initial data fetch successful, found %d vehicles",
            coordinator.get_vehicle_count(),
        )
    except UpdateFailed as err:
        _LOGGER.exception("Failed to fetch initial data")
        raise ConfigEntryNotReady(f"Unable to connect to AutoPi API: {err}") from err

    # Create position coordinator (independent of base coordinator)
    _LOGGER.debug("Creating position data coordinator")
    position_coordinator = AutoPiPositionCoordinator(hass, entry, coordinator)
    coordinators["position"] = position_coordinator

    # Perform initial position data fetch in parallel
    try:
        _LOGGER.debug("Performing initial position data fetch")
        await position_coordinator.async_config_entry_first_refresh()
        _LOGGER.debug("Initial position data fetch successful")
    except UpdateFailed:
        # Position fetch failures are not critical
        _LOGGER.warning("Failed to fetch initial position data")

    # Create trip coordinator
    _LOGGER.debug("Creating trip data coordinator")
    trip_coordinator = AutoPiTripCoordinator(hass, entry, coordinator)
    coordinators["trip"] = trip_coordinator

    # Perform initial trip data fetch
    try:
        _LOGGER.debug("Performing initial trip data fetch")
        await trip_coordinator.async_config_entry_first_refresh()
        _LOGGER.debug("Initial trip data fetch successful")
    except UpdateFailed:
        # Trip fetch failures are not critical
        _LOGGER.warning("Failed to fetch initial trip data")

    _log_startup_summary(
        entry,
        coordinator,
        [coordinator, position_coordinator, trip_coordinator],
    )

    # Log coordinator status
    _LOGGER.debug("Coordinator setup complete")
    for coord_name, coord in coordinators.items():
        if coord:
            _LOGGER.debug(
                "Coordinator %s: interval=%s, last_update_success=%s",
                coord_name,
                coord.update_interval,
                coord.last_update_success,
            )

    # Initialize auto-zero manager with storage
    _LOGGER.debug("[AUTO-ZERO INIT] Initializing auto-zero manager")
    auto_zero_manager = get_auto_zero_manager()
    await auto_zero_manager.async_initialize(hass)
    _LOGGER.debug(
        "[AUTO-ZERO INIT] Auto-zero manager initialized, auto_zero_enabled=%s",
        entry.options.get(CONF_AUTO_ZERO_ENABLED, False),
    )

    # Log current options for debugging
    _LOGGER.debug(
        "AutoPi integration options: %s",
        entry.options,
    )

    # Store coordinators
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinators": coordinators,
        # Keep these for backward compatibility
        "coordinator": coordinator,
        "position_coordinator": position_coordinator,
        "trip_coordinator": trip_coordinator,
    }

    _LOGGER.debug(
        "Successfully set up AutoPi integration with update interval: %d min",
        entry.options.get(CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES),
    )

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register update listener for options
    entry.async_on_unload(entry.add_update_listener(async_update_options))

    _LOGGER.debug("AutoPi integration setup completed successfully for entry %s", entry.entry_id)

    # Schedule first update for all coordinators after setup is complete
    # This ensures the update cycle continues after the initial refresh
    for coord_name, coord in coordinators.items():
        if coord and coord.update_interval:
            _LOGGER.debug(
                "Requesting refresh for %s coordinator to ensure update cycle continues",
                coord_name,
            )
            await coord.async_request_refresh()

    return True


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Update options.

    Args:
        hass: Home Assistant instance
        entry: Configuration entry with updated options
    """
    _LOGGER.debug("Updating options for entry %s", entry.entry_id)

    # Get the data
    data = hass.data[DOMAIN][entry.entry_id]

    # Check if any intervals have changed
    intervals_changed = False

    # Check fast interval for all coordinators
    new_fast_interval = entry.options.get(
        CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
    )

    # Check all coordinators for interval changes
    for coord_name, coordinator in data.get("coordinators", {}).items():
        if coordinator:
            current_interval_minutes = (
                coordinator.update_interval.total_seconds() / 60
                if coordinator.update_interval
                else DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
            )
            if new_fast_interval != current_interval_minutes:
                intervals_changed = True
                _LOGGER.debug(
                    "Update interval for %s changed from %d to %d minutes",
                    coord_name,
                    current_interval_minutes,
                    new_fast_interval,
                )

    if intervals_changed:
        _LOGGER.warning("Update interval change requires integration reload to take effect")
        # Schedule a reload
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        # Just trigger a refresh on all coordinators
        for coord in data.get("coordinators", {}).values():
            await coord.async_request_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry.

    Args:
        hass: Home Assistant instance
        entry: Configuration entry to unload

    Returns:
        bool: True if unload successful
    """
    _LOGGER.debug("Unloading AutoPi integration for entry %s", entry.entry_id)

    # Unload platforms
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        # Remove coordinators
        hass.data[DOMAIN].pop(entry.entry_id)

        _LOGGER.debug("Successfully unloaded AutoPi integration for entry %s", entry.entry_id)

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry.

    Args:
        hass: Home Assistant instance
        entry: Configuration entry to reload
    """
    _LOGGER.debug("Reloading AutoPi integration for entry %s", entry.entry_id)
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
