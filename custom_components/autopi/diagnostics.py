"""Config-entry diagnostics for the AutoPi integration."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from .const import (
    CONF_AUTO_ZERO_ENABLED,
    CONF_BASE_URL,
    CONF_DISCOVERY_ENABLED,
    CONF_SELECTED_VEHICLES,
    CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
    CONF_UPDATE_INTERVAL_FAST,
    DEFAULT_BASE_URL,
    DEFAULT_SUPPRESS_ACCEL_WHEN_STATIONARY,
    DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
)
from .data_field_sensors import FIELD_ID_TO_SENSOR_CLASS
from .position_sensors import POSITION_FIELD_TO_SENSOR_CLASS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import AutoPiDataUpdateCoordinator
    from .types import AutoPiConfigEntry, AutoPiRuntimeData, DataFieldValue

KNOWN_MAPPED_FIELDS: frozenset[str] = frozenset(
    FIELD_ID_TO_SENSOR_CLASS.keys() | POSITION_FIELD_TO_SENSOR_CLASS.keys()
)


def _format_utc_iso(value: datetime | str | None) -> str | None:
    """Format a timestamp as an ISO 8601 UTC string."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return dt.isoformat().replace("+00:00", "Z")
    if isinstance(value, str):
        return value
    return None


def _build_config_entry_summary(config_entry: AutoPiConfigEntry) -> dict[str, Any]:
    """Build an allowlisted summary of config entry settings without secrets or IDs."""
    selected_vehicles = config_entry.data.get(CONF_SELECTED_VEHICLES)
    return {
        "version": config_entry.version,
        "minor_version": config_entry.minor_version,
        "custom_base_url": config_entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL)
        != DEFAULT_BASE_URL,
        "vehicle_selection_mode": "all" if selected_vehicles is None else "selected",
        "selected_vehicle_count": len(selected_vehicles) if selected_vehicles is not None else None,
        "options": {
            "update_interval_fast": int(
                config_entry.options.get(
                    CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
                )
            ),
            "discovery_enabled": bool(config_entry.options.get(CONF_DISCOVERY_ENABLED, True)),
            "auto_zero_enabled": bool(config_entry.options.get(CONF_AUTO_ZERO_ENABLED, False)),
            "suppress_accel_when_stationary": bool(
                config_entry.options.get(
                    CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
                    DEFAULT_SUPPRESS_ACCEL_WHEN_STATIONARY,
                )
            ),
        },
    }


def _build_coordinator_health(coordinator: AutoPiDataUpdateCoordinator) -> dict[str, Any]:
    """Build an allowlisted health summary for one coordinator."""
    update_interval = coordinator.update_interval
    last_duration = coordinator.last_update_duration
    last_exception = coordinator.last_exception
    update_count = getattr(coordinator, "_update_count", None)
    total_api_calls = getattr(coordinator, "_total_api_calls", None)
    failed_api_calls = getattr(coordinator, "_failed_api_calls", None)

    return {
        "update_interval_seconds": (
            update_interval.total_seconds() if update_interval is not None else None
        ),
        "last_update_success": bool(coordinator.last_update_success),
        "last_update_duration_seconds": (
            round(last_duration, 3) if last_duration is not None else None
        ),
        "update_count": update_count if isinstance(update_count, int) else None,
        "total_api_calls": total_api_calls if isinstance(total_api_calls, int) else None,
        "failed_api_calls": failed_api_calls if isinstance(failed_api_calls, int) else None,
        "success_rate": round(float(coordinator.success_rate), 2),
        "last_exception_type": type(last_exception).__name__
        if last_exception is not None
        else None,
    }


def _build_data_field_schemas(
    data_fields: dict[str, DataFieldValue] | None,
) -> list[dict[str, Any]]:
    """Build allowlisted field metadata without serialising raw telemetry values."""
    if not data_fields:
        return []

    schemas: list[dict[str, Any]] = []
    for field_key in sorted(data_fields):
        field = data_fields[field_key]
        schemas.append(
            {
                "field_id": field_key,
                "value_type": str(field.value_type),
                "frequency": float(field.frequency),
                "last_seen": _format_utc_iso(field.last_seen),
                "mapped_sensor": field_key in KNOWN_MAPPED_FIELDS,
            }
        )
    return schemas


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    config_entry: AutoPiConfigEntry,
) -> dict[str, Any]:
    """Return allowlisted, redacted diagnostics for an AutoPi config entry."""
    config_summary = _build_config_entry_summary(config_entry)
    runtime_data: AutoPiRuntimeData | None = getattr(config_entry, "runtime_data", None)
    if runtime_data is None:
        return {
            "config_entry": config_summary,
            "runtime_loaded": False,
            "coordinators": {},
            "unsupported_endpoints": {
                "global": [],
                "per_vehicle": {},
            },
            "summary": {
                "discovered_vehicle_count": 0,
                "selected_vehicle_count": 0,
                "total_device_count": 0,
            },
            "vehicles": [],
        }

    coordinators = runtime_data.coordinators
    coordinator_health = {
        name: _build_coordinator_health(coord) for name, coord in coordinators.items()
    }

    unsupported_global: set[str] = set()
    unsupported_per_vehicle: dict[str, set[str]] = {}
    for coord in coordinators.values():
        global_keys, per_vehicle_keys = coord.get_unsupported_endpoints()
        unsupported_global.update(global_keys)
        for vehicle_id, keys in per_vehicle_keys.items():
            unsupported_per_vehicle.setdefault(vehicle_id, set()).update(keys)

    base_coord = runtime_data.coordinator
    pos_coord = runtime_data.position_coordinator
    trip_coord = runtime_data.trip_coordinator

    base_data = base_coord.data or {}
    pos_data = pos_coord.data or {}
    trip_data = trip_coord.data or {}

    vehicle_ids = sorted(
        set(base_data) | set(pos_data) | set(trip_data) | set(unsupported_per_vehicle)
    )

    anonymized_per_vehicle = {
        f"vehicle_{idx}": sorted(unsupported_per_vehicle[vehicle_id])
        for idx, vehicle_id in enumerate(vehicle_ids)
        if unsupported_per_vehicle.get(vehicle_id)
    }

    vehicles_summary: list[dict[str, Any]] = []
    for idx, vehicle_id in enumerate(vehicle_ids):
        base_vehicle = base_data.get(vehicle_id)
        pos_vehicle = pos_data.get(vehicle_id)
        trip_vehicle = trip_data.get(vehicle_id)
        primary_vehicle = base_vehicle or pos_vehicle or trip_vehicle

        device_count = len(primary_vehicle.devices) if primary_vehicle is not None else 0
        has_position = bool(
            (pos_vehicle is not None and pos_vehicle.position is not None)
            or (base_vehicle is not None and base_vehicle.position is not None)
        )
        trip_count = (
            trip_vehicle.trip_count
            if trip_vehicle is not None
            else (base_vehicle.trip_count if base_vehicle is not None else 0)
        )
        raw_fields = (
            (pos_vehicle.data_fields if pos_vehicle and pos_vehicle.data_fields else None)
            or (base_vehicle.data_fields if base_vehicle and base_vehicle.data_fields else None)
            or (trip_vehicle.data_fields if trip_vehicle and trip_vehicle.data_fields else None)
        )
        field_schemas = _build_data_field_schemas(raw_fields)

        vehicles_summary.append(
            {
                "vehicle_index": idx,
                "device_count": device_count,
                "has_position": has_position,
                "trip_count": trip_count,
                "data_field_count": len(field_schemas),
                "data_fields": field_schemas,
            }
        )

    all_vehicles = base_coord.all_vehicles or []
    return {
        "config_entry": config_summary,
        "runtime_loaded": True,
        "coordinators": coordinator_health,
        "unsupported_endpoints": {
            "global": sorted(unsupported_global),
            "per_vehicle": anonymized_per_vehicle,
        },
        "summary": {
            "discovered_vehicle_count": len(all_vehicles),
            "selected_vehicle_count": base_coord.get_vehicle_count(),
            "total_device_count": sum(len(vehicle.devices) for vehicle in all_vehicles),
        },
        "vehicles": vehicles_summary,
    }
