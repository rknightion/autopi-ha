"""Support for AutoPi device tracking."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import AutoPiDataUpdateCoordinator
from .entities.base import AutoPiVehicleEntity
from .types import AutoPiConfigEntry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AutoPiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AutoPi device tracker from a config entry."""
    position_coordinator = config_entry.runtime_data.position_coordinator

    registered: set[str] = set()

    @callback
    def _async_add_trackers() -> None:
        if not position_coordinator.last_update_success:
            return
        entities = []
        for vehicle_id in position_coordinator.data or {}:
            if vehicle_id not in registered:
                entities.append(AutoPiDeviceTracker(position_coordinator, vehicle_id))
                registered.add(vehicle_id)
        if entities:
            async_add_entities(entities)
            _LOGGER.debug("Added %d AutoPi device tracker entities", len(entities))

    config_entry.async_on_unload(position_coordinator.async_add_listener(_async_add_trackers))
    _async_add_trackers()


class AutoPiDeviceTracker(AutoPiVehicleEntity, TrackerEntity):
    """Representation of an AutoPi vehicle tracker."""

    def __init__(
        self,
        coordinator: AutoPiDataUpdateCoordinator,
        vehicle_id: str,
    ) -> None:
        """Initialize the device tracker.

        Args:
            coordinator: The data coordinator
            vehicle_id: The vehicle ID
        """
        super().__init__(coordinator, vehicle_id, "tracker")
        self._attr_icon = "mdi:car"
        self._attr_name = None  # Use the device name

    @property
    def source_type(self) -> SourceType:
        """Return the source type, eg gps or router, of the device."""
        return SourceType.GPS

    @property
    def latitude(self) -> float | None:  # ty: ignore[incompatible-property-override] - Keep this HA property uncached.
        """Return latitude value of the device."""
        if self.vehicle and self.vehicle.data_fields:
            loc_field = self.vehicle.data_fields.get("track.pos.loc")
            if loc_field and isinstance(loc_field.last_value, dict):
                return loc_field.last_value.get("lat")
        # Fallback to position if available
        if self.vehicle and self.vehicle.position:
            return self.vehicle.position.latitude
        return None

    @property
    def longitude(self) -> float | None:  # ty: ignore[incompatible-property-override] - Keep this HA property uncached.
        """Return longitude value of the device."""
        if self.vehicle and self.vehicle.data_fields:
            loc_field = self.vehicle.data_fields.get("track.pos.loc")
            if loc_field and isinstance(loc_field.last_value, dict):
                return loc_field.last_value.get("lon")
        # Fallback to position if available
        if self.vehicle and self.vehicle.position:
            return self.vehicle.position.longitude
        return None

    @property
    def location_accuracy(self) -> int:  # ty: ignore[incompatible-property-override] - Keep this HA property uncached.
        """Return the location accuracy of the device.

        Value in meters.
        """
        # Calculate accuracy based on satellite count
        if self.vehicle and self.vehicle.data_fields:
            nsat_field = self.vehicle.data_fields.get("track.pos.nsat")
            if nsat_field and nsat_field.last_value is not None:
                num_satellites = int(nsat_field.last_value)
                if num_satellites < 4:
                    return 100
                elif num_satellites == 4:
                    return 30
                elif num_satellites == 5:
                    return 20
                elif num_satellites == 6:
                    return 15
                elif num_satellites == 7:
                    return 11
                elif num_satellites in (8, 9):
                    return 8
                elif num_satellites in (10, 11):
                    return 5
                else:  # 12+
                    return 3
        # Fallback to position if available
        if self.vehicle and self.vehicle.position:
            return int(self.vehicle.position.location_accuracy)
        return 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes of the device."""
        # Only return static vehicle attributes from parent class
        # Don't include frequently changing position data to avoid database bloat
        return super().extra_state_attributes
