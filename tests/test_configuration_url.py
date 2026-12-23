"""Device "visit" links must point at a host that resolves."""

from __future__ import annotations

import pytest

from custom_components.autopi.sensor import (
    AutoPiFleetAlertCountSensor,
    AutoPiFleetVehicleSummarySensor,
    AutoPiUpdateDurationSensor,
    AutoPiVehicleCountSensor,
    AutoPiVehicleSensor,
)


@pytest.mark.parametrize(
    "build",
    [
        lambda coordinator, _: AutoPiVehicleCountSensor(coordinator),
        lambda coordinator, _: AutoPiFleetAlertCountSensor(coordinator),
        lambda coordinator, _: AutoPiFleetVehicleSummarySensor(
            coordinator, "active_vehicles", "Active Vehicles", "mdi:car"
        ),
        lambda coordinator, _: AutoPiUpdateDurationSensor(coordinator, {"base": coordinator}),
        lambda coordinator, vehicle: AutoPiVehicleSensor(coordinator, str(vehicle.id)),
    ],
    ids=["vehicle_count", "fleet_alerts", "fleet_summary", "update_duration", "vehicle"],
)
async def test_device_configuration_url(build, mock_coordinator, mock_vehicle):
    """Every device the integration registers links to the AutoPi web app."""
    mock_coordinator.data = {str(mock_vehicle.id): mock_vehicle}

    device_info = build(mock_coordinator, mock_vehicle).device_info

    assert device_info.configuration_url == "https://my.autopi.io"
