"""Tests for AutoPi event entities."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.autopi.coordinator import (
    ENDPOINT_KEY_OBD_DTCS,
    ENDPOINT_KEY_RFID_EVENTS,
    ENDPOINT_KEY_SIMPLIFIED_EVENTS,
)
from custom_components.autopi.event import (
    AutoPiDtcEventEntity,
    AutoPiRfidEventEntity,
    AutoPiSimplifiedEventEntity,
    AutoPiVehicleEvent,
    async_setup_entry,
)
from custom_components.autopi.types import AutoPiEvent, AutoPiRuntimeData, AutoPiVehicle


@pytest.fixture
def mock_vehicle():
    """Create a mock vehicle."""
    return AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2022,
        type="ICE",
        battery_voltage=12,
        devices=["device1", "device2"],
        make_id=1,
        model_id=2,
    )


@pytest.fixture
def mock_coordinator(mock_vehicle):
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.data = {"123": mock_vehicle}
    coordinator.last_update_success = True
    coordinator.get_device_events = MagicMock(return_value=[])
    return coordinator


@pytest.fixture
def mock_event():
    """Create a mock event."""
    return AutoPiEvent(
        timestamp=datetime.now(),
        tag="vehicle/battery/charging",
        area="vehicle/battery",
        event_type="charging",
        data={"event.vehicle.battery.level": 95},
        device_id="device1",
    )


async def test_event_entity_init(mock_coordinator, mock_vehicle):
    """Test event entity initialization."""
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")

    assert event_entity.vehicle == mock_vehicle
    assert event_entity._device_ids == ["device1", "device2"]
    assert event_entity.name == "Events"
    assert event_entity.available is True
    assert "charging" in event_entity._attr_event_types


async def test_event_entity_unavailable(mock_coordinator):
    """Test event entity when vehicle is unavailable."""
    mock_coordinator.data = {}
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")

    assert event_entity.vehicle is None
    assert event_entity._device_ids == []
    assert event_entity.available is False


async def test_event_entity_attributes(mock_coordinator, mock_vehicle, mock_event):
    """Test event entity attributes."""

    # Return event only for device1, empty for device2
    def get_device_events(device_id):
        if device_id == "device1":
            return [mock_event]
        return []

    mock_coordinator.get_device_events.side_effect = get_device_events

    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")
    attrs = event_entity.extra_state_attributes

    assert "recent_events" in attrs
    assert len(attrs["recent_events"]) == 1
    assert attrs["recent_events"][0]["device_id"] == "device1"
    assert attrs["recent_events"][0]["area"] == "vehicle/battery"
    assert attrs["recent_events"][0]["event"] == "charging"


async def test_event_entity_event_handling(hass: HomeAssistant, mock_coordinator, mock_vehicle):
    """Test event entity handles device events."""
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")
    event_entity.hass = hass
    event_entity._trigger_event = MagicMock()
    event_entity.async_write_ha_state = MagicMock()

    await event_entity.async_added_to_hass()

    # Simulate a device event
    event_data = {
        "device_id": "device1",
        "vehicle_id": "123",
        "timestamp": datetime.now().isoformat(),
        "tag": "vehicle/battery/charging",
        "area": "vehicle/battery",
        "event_type": "charging",
        "data": {"event.vehicle.battery.level": 95},
    }

    # Fire the event
    hass.bus.async_fire("autopi_device_event", event_data)
    await hass.async_block_till_done()

    # Check that the event was triggered
    event_entity._trigger_event.assert_called_once_with(
        "charging",
        {
            "device_id": "device1",
            "timestamp": event_data["timestamp"],
            "tag": "vehicle/battery/charging",
            "area": "vehicle/battery",
            "data": {"event.vehicle.battery.level": 95},
            "original_event_type": "charging",
        },
    )
    event_entity.async_write_ha_state.assert_called_once()


async def test_event_entity_ignores_other_vehicles(
    hass: HomeAssistant, mock_coordinator, mock_vehicle
):
    """Test event entity ignores events from other vehicles."""
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")
    event_entity.hass = hass
    event_entity._trigger_event = MagicMock()

    await event_entity.async_added_to_hass()

    # Simulate a device event from a different vehicle
    event_data = {
        "device_id": "device3",
        "vehicle_id": "456",  # Different vehicle
        "timestamp": datetime.now().isoformat(),
        "tag": "vehicle/battery/charging",
        "area": "vehicle/battery",
        "event_type": "charging",
        "data": {},
    }

    # Fire the event
    hass.bus.async_fire("autopi_device_event", event_data)
    await hass.async_block_till_done()

    # Check that the event was NOT triggered
    event_entity._trigger_event.assert_not_called()


async def test_event_entity_unknown_event_type(
    hass: HomeAssistant, mock_coordinator, mock_vehicle, caplog
):
    """Test event entity handles unknown event types."""
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")
    event_entity.hass = hass
    event_entity._trigger_event = MagicMock()
    event_entity.async_write_ha_state = MagicMock()

    await event_entity.async_added_to_hass()

    # Simulate a device event with unknown type
    event_data = {
        "device_id": "device1",
        "vehicle_id": "123",
        "timestamp": datetime.now().isoformat(),
        "tag": "vehicle/new_feature/action",
        "area": "vehicle/new_feature",
        "event_type": "some_new_event_type",
        "data": {"custom": "data"},
    }

    # Fire the event
    hass.bus.async_fire("autopi_device_event", event_data)
    await hass.async_block_till_done()

    # Check that the event was triggered with "unknown" type
    event_entity._trigger_event.assert_called_once_with(
        "unknown",
        {
            "device_id": "device1",
            "timestamp": event_data["timestamp"],
            "tag": "vehicle/new_feature/action",
            "area": "vehicle/new_feature",
            "data": {"custom": "data"},
            "original_event_type": "some_new_event_type",
        },
    )
    event_entity.async_write_ha_state.assert_called_once()

    # Check that a warning was logged
    assert "Unknown event type 'some_new_event_type'" in caplog.text


async def test_event_setup_skips_unsupported_endpoints(hass: HomeAssistant):
    """Test event setup skips unsupported endpoints."""
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry"

    vehicle = AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2022,
        type="ICE",
        battery_voltage=12,
        devices=["device1"],
        make_id=1,
        model_id=2,
    )

    coordinator = MagicMock()
    coordinator.data = {"123": vehicle}
    coordinator.last_update_success = True

    def is_supported(endpoint_key, vehicle_id=None):
        if endpoint_key in {
            ENDPOINT_KEY_SIMPLIFIED_EVENTS,
            ENDPOINT_KEY_RFID_EVENTS,
        }:
            return False
        if endpoint_key == ENDPOINT_KEY_OBD_DTCS:
            return True
        return True

    coordinator.is_endpoint_supported = MagicMock(side_effect=is_supported)

    mock_entry.runtime_data = AutoPiRuntimeData(coordinator, MagicMock(), MagicMock())

    added_entities = []

    def mock_add_entities(entities):
        added_entities.extend(entities)

    await async_setup_entry(hass, mock_entry, mock_add_entities)

    assert any(isinstance(e, AutoPiVehicleEvent) for e in added_entities)
    assert any(isinstance(e, AutoPiDtcEventEntity) for e in added_entities)
    assert not any(isinstance(e, AutoPiSimplifiedEventEntity) for e in added_entities)
    assert not any(isinstance(e, AutoPiRfidEventEntity) for e in added_entities)


async def test_event_entity_tracks_devices_added_and_changed_after_setup(
    hass: HomeAssistant, mock_coordinator
):
    """Test event entity picks up devices linked or changed after setup."""
    vehicle_no_devices = AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2022,
        type="ICE",
        battery_voltage=12,
        devices=[],
        make_id=1,
        model_id=2,
    )
    mock_coordinator.data = {"123": vehicle_no_devices}
    mock_coordinator.last_update_success = True

    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")
    event_entity.hass = hass
    event_entity._trigger_event = MagicMock()
    event_entity.async_write_ha_state = MagicMock()
    await event_entity.async_added_to_hass()

    assert event_entity.available is False

    # Events before any device is linked are ignored.
    hass.bus.async_fire(
        "autopi_device_event",
        {
            "device_id": "device1",
            "vehicle_id": "123",
            "timestamp": datetime.now().isoformat(),
            "tag": "vehicle/battery/charging",
            "area": "vehicle/battery",
            "event_type": "charging",
            "data": {},
        },
    )
    await hass.async_block_till_done()
    event_entity._trigger_event.assert_not_called()

    # Later coordinator update links device1 to the vehicle.
    vehicle_with_device1 = AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2022,
        type="ICE",
        battery_voltage=12,
        devices=["device1"],
        make_id=1,
        model_id=2,
    )
    mock_coordinator.data = {"123": vehicle_with_device1}

    assert event_entity.available is True

    first_ts = datetime.now().isoformat()
    hass.bus.async_fire(
        "autopi_device_event",
        {
            "device_id": "device1",
            "vehicle_id": "123",
            "timestamp": first_ts,
            "tag": "vehicle/battery/charging",
            "area": "vehicle/battery",
            "event_type": "charging",
            "data": {"level": 90},
        },
    )
    await hass.async_block_till_done()
    assert event_entity._trigger_event.call_count == 1
    event_entity._trigger_event.assert_called_with(
        "charging",
        {
            "device_id": "device1",
            "timestamp": first_ts,
            "tag": "vehicle/battery/charging",
            "area": "vehicle/battery",
            "data": {"level": 90},
            "original_event_type": "charging",
        },
    )

    # Later coordinator update replaces device1 with device2.
    vehicle_with_device2 = AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2022,
        type="ICE",
        battery_voltage=12,
        devices=["device2"],
        make_id=1,
        model_id=2,
    )
    mock_coordinator.data = {"123": vehicle_with_device2}

    device2_event = AutoPiEvent(
        timestamp=datetime.now(),
        tag="vehicle/engine/start",
        area="vehicle/engine",
        event_type="start",
        data={},
        device_id="device2",
    )
    mock_coordinator.get_device_events.side_effect = lambda did: (
        [device2_event] if did == "device2" else []
    )

    # Events from the old device1 are ignored; events from device2 are handled.
    hass.bus.async_fire(
        "autopi_device_event",
        {
            "device_id": "device1",
            "vehicle_id": "123",
            "timestamp": datetime.now().isoformat(),
            "tag": "vehicle/battery/charging",
            "area": "vehicle/battery",
            "event_type": "charging",
            "data": {},
        },
    )
    await hass.async_block_till_done()
    assert event_entity._trigger_event.call_count == 1

    second_ts = datetime.now().isoformat()
    hass.bus.async_fire(
        "autopi_device_event",
        {
            "device_id": "device2",
            "vehicle_id": "123",
            "timestamp": second_ts,
            "tag": "vehicle/engine/start",
            "area": "vehicle/engine",
            "event_type": "start",
            "data": {},
        },
    )
    await hass.async_block_till_done()
    assert event_entity._trigger_event.call_count == 2
    event_entity._trigger_event.assert_called_with(
        "start",
        {
            "device_id": "device2",
            "timestamp": second_ts,
            "tag": "vehicle/engine/start",
            "area": "vehicle/engine",
            "data": {},
            "original_event_type": "start",
        },
    )
    attrs = event_entity.extra_state_attributes
    assert [e["device_id"] for e in attrs["recent_events"]] == ["device2"]


async def test_event_entity_unavailable_on_failed_coordinator_update(mock_coordinator):
    """Test event entity is unavailable when the last coordinator update failed."""
    mock_coordinator.last_update_success = True
    event_entity = AutoPiVehicleEvent(mock_coordinator, "123")

    assert event_entity.available is True

    mock_coordinator.last_update_success = False
    assert event_entity.available is False

    mock_coordinator.last_update_success = True
    assert event_entity.available is True
