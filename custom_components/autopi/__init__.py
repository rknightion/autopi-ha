"""The AutoPi integration for Home Assistant."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util.hass_dict import HassKey

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .types import AutoPiConfigEntry, AutoPiVehicle

from .auto_zero import get_auto_zero_manager
from .const import (
    CONF_API_KEY,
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
    RELOAD_SUPPRESS_LISTENER_KEY,
)
from .coordinator import (
    AutoPiDataUpdateCoordinator,
    AutoPiPositionCoordinator,
    AutoPiTripCoordinator,
)
from .types import AutoPiRuntimeData

_LOGGER = logging.getLogger(__name__)

_REMOVED_VEHICLES_STORAGE_VERSION = 1
_REMOVED_VEHICLES_STORAGE_KEY = f"{DOMAIN}.removed_vehicles"


@dataclass
class _RemovedVehiclesState:
    """Pending all-vehicle removals persisted across restarts."""

    store: Store[dict[str, list[str]]]
    by_entry: dict[str, set[str]] = field(default_factory=dict)
    loaded: bool = False
    load_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    save_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


# Pending removals outlive a coordinator and HA restarts, but are not config or user selection.
_REMOVED_VEHICLES: HassKey[_RemovedVehiclesState] = HassKey("autopi_removed_vehicles")


def _get_removed_vehicles_state(hass: HomeAssistant) -> _RemovedVehiclesState:
    """Return the per-Home-Assistant removed-vehicles state holder."""
    state = hass.data.get(_REMOVED_VEHICLES)
    if state is None:
        state = _RemovedVehiclesState(
            store=Store[dict[str, list[str]]](
                hass,
                _REMOVED_VEHICLES_STORAGE_VERSION,
                _REMOVED_VEHICLES_STORAGE_KEY,
            )
        )
        hass.data[_REMOVED_VEHICLES] = state
    return state


async def _async_ensure_removed_vehicles_loaded(state: _RemovedVehiclesState) -> None:
    """Load persisted pending removals once per Home Assistant startup."""
    if state.loaded:
        return
    async with state.load_lock:
        if state.loaded:
            return
        try:
            raw = await state.store.async_load()
        except (HomeAssistantError, OSError, ValueError, TypeError) as err:
            _LOGGER.warning("Failed to load removed vehicles from storage: %s", err)
            raw = None
        if isinstance(raw, dict):
            for entry_id, vehicle_ids in raw.items():
                if isinstance(entry_id, str) and isinstance(vehicle_ids, list):
                    cleaned = {
                        str(vehicle_id) for vehicle_id in vehicle_ids if vehicle_id is not None
                    }
                    if cleaned:
                        state.by_entry[entry_id] = cleaned
        state.loaded = True


async def _async_save_removed_vehicles(state: _RemovedVehiclesState) -> None:
    """Persist pending removals across restarts, removing empty storage."""
    async with state.save_lock:
        payload = {
            entry_id: sorted(vehicle_ids)
            for entry_id, vehicle_ids in state.by_entry.items()
            if vehicle_ids
        }
        try:
            if payload:
                await state.store.async_save(payload)
            else:
                await state.store.async_remove()
        except (HomeAssistantError, OSError) as err:
            _LOGGER.warning("Failed to save removed vehicles to storage: %s", err)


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


async def async_setup_entry(hass: HomeAssistant, entry: AutoPiConfigEntry) -> bool:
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

    removed_state = _get_removed_vehicles_state(hass)
    await _async_ensure_removed_vehicles_loaded(removed_state)
    if entry.data.get(CONF_SELECTED_VEHICLES) is None:
        removed_vehicle_ids = removed_state.by_entry.setdefault(entry.entry_id, set())
    else:
        removed_vehicle_ids = set()
        if removed_state.by_entry.pop(entry.entry_id, None):
            await _async_save_removed_vehicles(removed_state)

    async def _save_removed_vehicles() -> None:
        await _async_save_removed_vehicles(removed_state)

    # Create the base coordinator for vehicle data
    _LOGGER.debug("Creating base vehicle data coordinator")
    coordinator = AutoPiDataUpdateCoordinator(
        hass,
        entry,
        removed_vehicle_ids=removed_vehicle_ids,
        on_removed_vehicles_changed=_save_removed_vehicles,
    )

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

    # Optional data must not put the whole entry into setup retry.
    _LOGGER.debug("Performing initial position data fetch")
    await position_coordinator.async_refresh()

    # Create trip coordinator
    _LOGGER.debug("Creating trip data coordinator")
    trip_coordinator = AutoPiTripCoordinator(hass, entry, coordinator)

    _LOGGER.debug("Performing initial trip data fetch")
    await trip_coordinator.async_refresh()

    runtime_data = AutoPiRuntimeData(
        coordinator,
        position_coordinator,
        trip_coordinator,
        initialized_vehicle_ids={str(vehicle_id) for vehicle_id in (coordinator.data or ())},
    )
    coordinators = runtime_data.coordinators
    _log_startup_summary(entry, coordinator, list(coordinators.values()))

    # Log coordinator status
    _LOGGER.debug("Coordinator setup complete")
    for coord_name, coord in coordinators.items():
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

    entry.runtime_data = runtime_data

    _LOGGER.debug(
        "Successfully set up AutoPi integration with update interval: %d min",
        entry.options.get(CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES),
    )

    # Set up platforms. A pending vehicle already present at setup needs no extra reload.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.data and removed_vehicle_ids.intersection(coordinator.data):
        removed_vehicle_ids.difference_update(coordinator.data)
        await _async_save_removed_vehicles(removed_state)

    # Register update listener for options
    entry.async_on_unload(entry.add_update_listener(async_update_options))

    _LOGGER.debug("AutoPi integration setup completed successfully for entry %s", entry.entry_id)

    return True


async def async_update_options(hass: HomeAssistant, entry: AutoPiConfigEntry) -> None:
    """Update options.

    Args:
        hass: Home Assistant instance
        entry: Configuration entry with updated options
    """
    _LOGGER.debug("Updating options for entry %s", entry.entry_id)

    if (suppressed := hass.data.get(RELOAD_SUPPRESS_LISTENER_KEY)) and entry.entry_id in suppressed:
        suppressed.discard(entry.entry_id)
        return

    base_coordinator = entry.runtime_data.coordinator
    coordinators = entry.runtime_data.coordinators

    # Check if any intervals have changed
    intervals_changed = False

    # Check fast interval for all coordinators
    new_fast_interval = entry.options.get(
        CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
    )

    # Check all coordinators for interval changes
    for coord_name, coordinator in coordinators.items():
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

    configured_selected = entry.data.get(CONF_SELECTED_VEHICLES)
    expected_selected = (
        None if configured_selected is None else {str(v) for v in configured_selected}
    )
    selection_changed = expected_selected != base_coordinator.selected_vehicle_ids
    api_key_changed = entry.data.get(CONF_API_KEY, "") != base_coordinator.configured_api_key

    if intervals_changed or selection_changed or api_key_changed:
        _LOGGER.debug(
            "Reloading entry %s after configuration update (intervals=%s, selection=%s, api_key=%s)",
            entry.entry_id,
            intervals_changed,
            selection_changed,
            api_key_changed,
        )
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        # Just trigger a refresh on all coordinators
        for coord in coordinators.values():
            await coord.async_request_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: AutoPiConfigEntry) -> bool:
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
        _LOGGER.debug("Successfully unloaded AutoPi integration for entry %s", entry.entry_id)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: AutoPiConfigEntry) -> None:
    """Forget pending removals when Home Assistant deletes the config entry."""
    removed_state = _get_removed_vehicles_state(hass)
    await _async_ensure_removed_vehicles_loaded(removed_state)
    if removed_state.by_entry.pop(entry.entry_id, None):
        await _async_save_removed_vehicles(removed_state)
    if suppressed := hass.data.get(RELOAD_SUPPRESS_LISTENER_KEY):
        suppressed.discard(entry.entry_id)
