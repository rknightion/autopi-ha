"""Entity and auto-zero failures are logged without vehicle or device ids."""

from __future__ import annotations

import logging
from datetime import UTC
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import pytest
from homeassistant.core import HomeAssistant, State

from custom_components.autopi.auto_zero import AutoZeroManager
from custom_components.autopi.data_field_sensors import (
    AccelerometerXSensor,
    AutoPiAutoZeroDataFieldSensor,
    AutoPiDataFieldSensorBase,
    BatteryChargeLevelSensor,
)
from custom_components.autopi.event import AutoPiVehicleEvent

VEHICLE = "987654321"
DEVICE = "987000111"


def _coordinator() -> Mock:
    coordinator = Mock()
    coordinator.data = {VEHICLE: Mock(devices=[DEVICE], data_fields={})}
    coordinator.config_entry.options = {}
    return coordinator


def _logged(caplog: pytest.LogCaptureFixture, expected: str) -> None:
    messages = [
        record.getMessage()
        for record in caplog.records
        if record.levelno > logging.DEBUG and record.name.startswith("custom_components.autopi")
    ]
    assert any(expected in message for message in messages)
    for message in messages:
        assert VEHICLE not in message
        assert DEVICE not in message


def test_sensor_read_failure(caplog: pytest.LogCaptureFixture) -> None:
    """A data field sensor that cannot be read names no id."""
    sensor = BatteryChargeLevelSensor(_coordinator(), VEHICLE)
    with patch.object(sensor, "_get_field_data", side_effect=RuntimeError("bad")):
        assert sensor.native_value is None

    _logged(caplog, "Error getting value")


def test_auto_zero_sensor_read_failure(caplog: pytest.LogCaptureFixture) -> None:
    """The restoring sensor's own error path names no id."""
    sensor = AccelerometerXSensor(_coordinator(), VEHICLE)
    with (
        patch.object(
            AutoPiDataFieldSensorBase,
            "native_value",
            new_callable=PropertyMock,
            side_effect=RuntimeError("bad"),
        ),
        patch.object(sensor, "_get_field_data", return_value=None),
    ):
        # The accelerometer subclass handles suppression first, so call the parent.
        assert AutoPiAutoZeroDataFieldSensor.native_value.fget(sensor) is None

    _logged(caplog, "Error getting value")


async def test_restore_failure(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    """A stored state that cannot be restored names no id."""
    sensor = AccelerometerXSensor(_coordinator(), VEHICLE)
    sensor.hass = hass
    sensor.async_get_last_state = AsyncMock(
        return_value=State("sensor.acceleration_x", "not-a-number")
    )
    await sensor.async_added_to_hass()

    _logged(caplog, "Failed to restore value")


async def test_device_event_warnings(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    """Unknown and failing device events name no id."""
    entity = AutoPiVehicleEvent(_coordinator(), VEHICLE)
    entity.hass = hass
    entity.async_write_ha_state = Mock()
    await entity.async_added_to_hass()
    event = {"device_id": DEVICE, "vehicle_id": VEHICLE, "event_type": "new/kind"}

    hass.bus.async_fire("autopi_device_event", event)
    await hass.async_block_till_done()
    _logged(caplog, "Unknown event type")

    entity.async_write_ha_state.side_effect = RuntimeError("bad")
    hass.bus.async_fire("autopi_device_event", event)
    await hass.async_block_till_done()
    _logged(caplog, "Error handling event")


def test_auto_zero_evaluation_failure(caplog: pytest.LogCaptureFixture) -> None:
    """A failed auto-zero evaluation names no id."""
    field_data = Mock()
    field_data.last_seen = Mock(tzinfo=UTC, isoformat=Mock(side_effect=RuntimeError))

    AutoZeroManager().should_zero_metric(VEHICLE, "obd.rpm.value", field_data, True)

    _logged(caplog, "Error evaluating auto-zero")
