"""Tests for AutoPi data field sensors."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import State

from custom_components.autopi.auto_zero import AUTO_ZERO_METRICS, AutoZeroManager
from custom_components.autopi.const import CONF_AUTO_ZERO_ENABLED, DATA_FIELD_TIMEOUT_MINUTES
from custom_components.autopi.data_field_sensors import (
    FIELD_ID_TO_SENSOR_CLASS,
    AmbientTemperatureSensor,
    AutoPiAutoZeroDataFieldSensor,
    AutoPiDataFieldSensor,
    BatteryChargeLevelSensor,
    BatteryChargingStateSensor,
    BatteryVoltageSensor,
    EVRemainingDistanceSensor,
    FuelRateECUSensor,
    FuelUsedGPSSensor,
    GSMSignalSensor,
    HVBatteryChargingStateSensor,
    HVBatteryCurrentSensor,
    HVBatteryEnergySensor,
    HVBatteryLifetimeEnergyChargedSensor,
    HVBatteryLifetimeEnergyUsedSensor,
    HVBatteryMaxCellVoltageSensor,
    HVBatteryMaxEnergySensor,
    HVBatterySocSensor,
    HVBatteryStateOfHealthSensor,
    HVBatteryVoltageSensor,
    OBDSpeedSensor,
    TotalOdometerSensor,
    create_data_field_sensors,
)
from custom_components.autopi.types import AutoPiVehicle, DataFieldValue


@pytest.fixture
def mock_coordinator():
    """Create a mock coordinator."""
    coordinator = Mock()
    coordinator.data = {}
    return coordinator


@pytest.fixture
def mock_vehicle():
    """Create a mock vehicle."""
    return AutoPiVehicle(
        id=123,
        name="Test Vehicle",
        license_plate="ABC123",
        vin="1234567890",
        year=2020,
        type="ICE",
        battery_voltage=12,
        devices=["device1"],
        make_id=1,
        model_id=1,
        position=None,
        data_fields={},
    )


def create_data_field(
    field_prefix: str,
    field_name: str,
    value: Any,
    value_type: str = "float",
    frequency: float = 1.0,
    last_update: datetime | None = None,
) -> DataFieldValue:
    """Create a data field value for testing."""
    if last_update is None:
        last_update = datetime.now(UTC)

    return DataFieldValue(
        field_prefix=field_prefix,
        field_name=field_name,
        frequency=frequency,
        value_type=value_type,
        title=f"{field_prefix}.{field_name}",
        last_seen=last_update,
        last_value=value,
        description="Test field",
        last_update=last_update,
    )


class TestAutoPiDataFieldSensor:
    """Test the base data field sensor class."""

    def test_sensor_initialization(self, mock_coordinator):
        """Test sensor initialization."""
        sensor = AutoPiDataFieldSensor(
            mock_coordinator,
            "123",
            "test.field",
            "Test Sensor",
            icon="mdi:test",
            device_class=SensorDeviceClass.TEMPERATURE,
            unit_of_measurement="°C",
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
        )

        assert sensor._field_id == "test.field"
        assert sensor._attr_name == "Test Sensor"
        assert sensor._attr_icon == "mdi:test"
        assert sensor._attr_device_class == SensorDeviceClass.TEMPERATURE
        assert sensor._attr_native_unit_of_measurement == "°C"
        assert sensor._attr_state_class == SensorStateClass.MEASUREMENT
        assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_native_value_with_current_data(self, mock_coordinator, mock_vehicle):
        """Test native_value returns current data when available."""
        field = create_data_field("test", "field", 42.0)
        mock_vehicle.data_fields = {"test.field": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = AutoPiDataFieldSensor(mock_coordinator, "123", "test.field", "Test")

        assert sensor.native_value == 42.0

    def test_native_value_with_stale_data(self, mock_coordinator, mock_vehicle):
        """Test native_value returns cached data when within timeout."""
        old_time = datetime.now(UTC) - timedelta(minutes=DATA_FIELD_TIMEOUT_MINUTES - 1)
        field = create_data_field("test", "field", 42.0, last_update=old_time)
        mock_vehicle.data_fields = {"test.field": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = AutoPiDataFieldSensor(mock_coordinator, "123", "test.field", "Test")

        # Get initial value
        assert sensor.native_value == 42.0

        # Remove field to simulate missing data
        mock_vehicle.data_fields = {}

        # Should still return cached value
        assert sensor.native_value == 42.0

    def test_native_value_with_expired_data(self, mock_coordinator, mock_vehicle):
        """Test native_value returns None when data is expired."""
        old_time = datetime.now(UTC) - timedelta(minutes=DATA_FIELD_TIMEOUT_MINUTES + 1)
        field = create_data_field("test", "field", 42.0, last_update=old_time)
        mock_vehicle.data_fields = {"test.field": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = AutoPiDataFieldSensor(mock_coordinator, "123", "test.field", "Test")

        # Get initial value
        assert sensor.native_value == 42.0

        # Remove field and set last update to expired
        mock_vehicle.data_fields = {}
        sensor._last_update_time = old_time

        # Should return None
        assert sensor.native_value is None

    def test_availability(self, mock_coordinator, mock_vehicle):
        """Test sensor availability."""
        mock_coordinator.data = {"123": mock_vehicle}
        mock_coordinator.last_update_success = True

        sensor = AutoPiDataFieldSensor(mock_coordinator, "123", "test.field", "Test")

        # Should be unavailable without data
        assert sensor.available is False

        # Add data field
        field = create_data_field("test", "field", 42.0)
        mock_vehicle.data_fields = {"test.field": field}

        # Should be available with data
        assert sensor.available is True

    def test_extra_state_attributes(self, mock_coordinator, mock_vehicle):
        """Test extra state attributes."""
        field = create_data_field("test", "field", 42.0, frequency=10.5)
        mock_vehicle.data_fields = {"test.field": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = AutoPiDataFieldSensor(mock_coordinator, "123", "test.field", "Test")

        attrs = sensor.extra_state_attributes

        assert attrs["frequency"] == 10.5
        assert attrs["field_id"] == "test.field"
        assert attrs["data_type"] == "float"
        assert attrs["description"] == "Test field"
        assert "last_seen" in attrs
        assert "vehicle_id" in attrs

    def test_battery_charging_state_sensor(self, mock_coordinator, mock_vehicle):
        """Test battery charging state sensor."""
        field = create_data_field("obd.bat", "state", "charging", "string")
        mock_vehicle.data_fields = {"obd.bat.state": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = BatteryChargingStateSensor(mock_coordinator, "123")

        assert sensor.native_value == "charging"
        assert sensor._attr_name == "Battery Charging State (OBD)"

    def test_fuel_rate_ecu_sensor(self, mock_coordinator, mock_vehicle):
        """Test ECU fuel rate sensor."""
        field = create_data_field("obd.fuel_rate", "value", 1.5, "float")
        mock_vehicle.data_fields = {"obd.fuel_rate.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = FuelRateECUSensor(mock_coordinator, "123")

        assert sensor.native_value == 1.5


class TestSpecificSensors:
    """Test specific sensor implementations."""

    def test_battery_charge_level_sensor(self, mock_coordinator, mock_vehicle):
        """Test battery charge level sensor."""
        field = create_data_field("obd.bat", "level", 85, "int")
        mock_vehicle.data_fields = {"obd.bat.level": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = BatteryChargeLevelSensor(mock_coordinator, "123")

        assert sensor.native_value == 85
        assert sensor._attr_name == "Battery Charge Level (OBD)"
        assert sensor._attr_device_class == SensorDeviceClass.BATTERY
        assert sensor._attr_native_unit_of_measurement == PERCENTAGE

    def test_battery_voltage_sensor(self, mock_coordinator, mock_vehicle):
        """Test battery voltage sensor."""
        field = create_data_field("obd.bat", "voltage", 12.7)
        mock_vehicle.data_fields = {"obd.bat.voltage": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = BatteryVoltageSensor(mock_coordinator, "123")

        assert sensor.native_value == 12.7
        assert sensor._attr_name == "Battery Voltage (OBD)"
        assert sensor._attr_device_class == SensorDeviceClass.VOLTAGE
        assert sensor._attr_native_unit_of_measurement == UnitOfElectricPotential.VOLT

    def test_gsm_signal_sensor(self, mock_coordinator, mock_vehicle):
        """Test GSM signal sensor percentage conversion."""
        field = create_data_field("std.gsm_signal", "value", 3, "int")
        mock_vehicle.data_fields = {"std.gsm_signal.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = GSMSignalSensor(mock_coordinator, "123")

        # 3/5 * 100 = 60
        assert sensor.native_value == 60
        assert sensor.native_unit_of_measurement == PERCENTAGE
        assert sensor._attr_native_unit_of_measurement == PERCENTAGE
        assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_obd_speed_sensor(self, mock_coordinator, mock_vehicle):
        """Test OBD speed sensor."""
        field = create_data_field("obd.speed", "value", 60, "int")
        mock_vehicle.data_fields = {"obd.speed.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = OBDSpeedSensor(mock_coordinator, "123")

        assert sensor.native_value == 60
        assert sensor._attr_name == "Vehicle Speed (OBD)"
        assert sensor._attr_device_class == SensorDeviceClass.SPEED
        assert sensor._attr_native_unit_of_measurement == UnitOfSpeed.KILOMETERS_PER_HOUR

    def test_odometer_sensor_conversion(self, mock_coordinator, mock_vehicle):
        """Test odometer sensor converts meters to kilometers."""
        field = create_data_field("std.total_odometer", "value", 35767143, "int")
        mock_vehicle.data_fields = {"std.total_odometer.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = TotalOdometerSensor(mock_coordinator, "123")

        # 35767143 m = 35767.1 km
        assert sensor.native_value == 35767.1
        assert sensor.native_unit_of_measurement == UnitOfLength.KILOMETERS
        assert sensor._attr_native_unit_of_measurement == UnitOfLength.KILOMETERS

    def test_temperature_sensor(self, mock_coordinator, mock_vehicle):
        """Test temperature sensor."""
        field = create_data_field("obd.ambient_air_temp", "value", 22, "int")
        mock_vehicle.data_fields = {"obd.ambient_air_temp.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = AmbientTemperatureSensor(mock_coordinator, "123")

        assert sensor.native_value == 22
        assert sensor._attr_name == "Ambient Temperature (OBD)"
        assert sensor._attr_device_class == SensorDeviceClass.TEMPERATURE
        assert sensor._attr_native_unit_of_measurement == UnitOfTemperature.CELSIUS


class TestEVBatterySensors:
    """Test EV high-voltage battery sensor implementations."""

    def test_hv_battery_soc_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery state of charge sensor."""
        field = create_data_field("obd.oem_battery_charge_level", "value", 67, "int")
        mock_vehicle.data_fields = {"obd.oem_battery_charge_level.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatterySocSensor(mock_coordinator, "123")

        assert sensor.native_value == 67
        assert sensor._attr_name == "HV Battery State of Charge"
        assert sensor._attr_device_class == SensorDeviceClass.BATTERY
        assert sensor._attr_native_unit_of_measurement == PERCENTAGE

    def test_hv_battery_state_of_health_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery state of health sensor is diagnostic."""
        field = create_data_field("obd.oem_battery_state_of_health", "value", 103, "int")
        mock_vehicle.data_fields = {"obd.oem_battery_state_of_health.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryStateOfHealthSensor(mock_coordinator, "123")

        assert sensor.native_value == 103
        assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_hv_battery_voltage_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery pack voltage sensor."""
        field = create_data_field("obd.oem_hv_battery_voltage", "value", 416.3, "float")
        mock_vehicle.data_fields = {"obd.oem_hv_battery_voltage.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryVoltageSensor(mock_coordinator, "123")

        assert sensor.native_value == 416.3
        assert sensor._attr_device_class == SensorDeviceClass.VOLTAGE
        assert sensor._attr_native_unit_of_measurement == UnitOfElectricPotential.VOLT

    def test_hv_battery_current_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery current sensor."""
        field = create_data_field("obd.oem_hv_battery_current", "value", 0, "float")
        mock_vehicle.data_fields = {"obd.oem_hv_battery_current.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryCurrentSensor(mock_coordinator, "123")

        assert sensor.native_value == 0
        assert sensor._attr_device_class == SensorDeviceClass.CURRENT

    def test_hv_battery_energy_sensor_conversion(self, mock_coordinator, mock_vehicle):
        """Test HV battery energy sensor converts from 0.1 kWh steps to kWh."""
        field = create_data_field("obd.oem_hv_battery_measured_energy", "value", 470.3, "float")
        mock_vehicle.data_fields = {"obd.oem_hv_battery_measured_energy.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryEnergySensor(mock_coordinator, "123")

        assert sensor.native_value == 47.0
        assert sensor._attr_device_class == SensorDeviceClass.ENERGY_STORAGE
        assert sensor._attr_state_class == SensorStateClass.MEASUREMENT
        assert sensor._attr_native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR

    def test_hv_battery_energy_sensor_ignores_non_numeric(self, mock_coordinator, mock_vehicle):
        """Test HV battery energy sensor returns None for a non-numeric value."""
        field = create_data_field(
            "obd.oem_hv_battery_measured_energy", "value", "unavailable", "str"
        )
        mock_vehicle.data_fields = {"obd.oem_hv_battery_measured_energy.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryEnergySensor(mock_coordinator, "123")

        assert sensor.native_value is None

    def test_hv_battery_max_cell_voltage_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery max cell voltage sensor reports volts unscaled."""
        field = create_data_field("obd.oem_hv_battery_max_cell_voltage", "value", 4.05, "float")
        mock_vehicle.data_fields = {"obd.oem_hv_battery_max_cell_voltage.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryMaxCellVoltageSensor(mock_coordinator, "123")

        assert sensor.native_value == 4.05
        assert sensor._attr_device_class == SensorDeviceClass.VOLTAGE
        assert sensor._attr_native_unit_of_measurement == UnitOfElectricPotential.VOLT
        assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_hv_battery_max_energy_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery max energy sensor shares the 0.1 kWh conversion."""
        field = create_data_field("obd.oem_hv_battery_max_energy", "value", 700.0, "float")
        mock_vehicle.data_fields = {"obd.oem_hv_battery_max_energy.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryMaxEnergySensor(mock_coordinator, "123")

        assert sensor.native_value == 70.0
        assert sensor._attr_device_class == SensorDeviceClass.ENERGY_STORAGE
        assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_ev_remaining_distance_sensor(self, mock_coordinator, mock_vehicle):
        """Test EV remaining range sensor reports kilometres unscaled."""
        field = create_data_field("obd.oem_remaining_distance", "value", 312, "int")
        mock_vehicle.data_fields = {"obd.oem_remaining_distance.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = EVRemainingDistanceSensor(mock_coordinator, "123")

        assert sensor.native_value == 312
        assert sensor._attr_device_class == SensorDeviceClass.DISTANCE
        assert sensor._attr_native_unit_of_measurement == UnitOfLength.KILOMETERS

    def test_hv_battery_lifetime_counters_are_raw(self, mock_coordinator, mock_vehicle):
        """Test lifetime energy counters pass values through with no unit."""
        used = create_data_field("obd.oem_hv_battery_lifetime_power_use", "value", 12345, "int")
        charged = create_data_field(
            "obd.oem_hv_battery_lifetime_charge_power", "value", 23456, "int"
        )
        mock_vehicle.data_fields = {
            "obd.oem_hv_battery_lifetime_power_use.value": used,
            "obd.oem_hv_battery_lifetime_charge_power.value": charged,
        }
        mock_coordinator.data = {"123": mock_vehicle}

        used_sensor = HVBatteryLifetimeEnergyUsedSensor(mock_coordinator, "123")
        charged_sensor = HVBatteryLifetimeEnergyChargedSensor(mock_coordinator, "123")

        assert used_sensor.native_value == 12345
        assert charged_sensor.native_value == 23456
        for sensor in (used_sensor, charged_sensor):
            assert sensor._attr_native_unit_of_measurement is None
            assert sensor._attr_device_class is None
            assert sensor._attr_state_class is None
            assert sensor._attr_entity_category == EntityCategory.DIAGNOSTIC

    def test_hv_battery_charging_state_sensor(self, mock_coordinator, mock_vehicle):
        """Test HV battery charging state sensor passes through the raw value."""
        field = create_data_field("obd.oem_battery_charge_state", "value", 0, "int")
        mock_vehicle.data_fields = {"obd.oem_battery_charge_state.value": field}
        mock_coordinator.data = {"123": mock_vehicle}

        sensor = HVBatteryChargingStateSensor(mock_coordinator, "123")

        assert sensor.native_value == 0
        assert sensor._attr_name == "HV Battery Charging State"


class TestSensorCreation:
    """Test sensor creation functions."""

    def test_create_data_field_sensors(self, mock_coordinator):
        """Test creating sensors from available fields."""
        available_fields = {
            "obd.bat.level",
            "obd.bat.voltage",
            "obd.speed.value",
            "std.total_odometer.value",
            "unknown.field.value",  # Should be ignored
        }

        sensors = create_data_field_sensors(mock_coordinator, "123", available_fields)

        # Should create 4 sensors (unknown field ignored)
        assert len(sensors) == 4

        # Check sensor types
        sensor_types = {type(sensor).__name__ for sensor in sensors}
        assert "BatteryChargeLevelSensor" in sensor_types
        assert "BatteryVoltageSensor" in sensor_types
        assert "OBDSpeedSensor" in sensor_types
        assert "TotalOdometerSensor" in sensor_types

    def test_create_ev_battery_sensors(self, mock_coordinator):
        """Test creating EV high-voltage battery sensors from available fields."""
        available_fields = {
            "obd.oem_battery_charge_level.value",
            "obd.oem_battery_state_of_health.value",
            "obd.oem_hv_battery_voltage.value",
            "obd.oem_hv_battery_current.value",
            "obd.oem_battery_temperature.value",
            "obd.oem_hv_battery_max_cell_temperature.value",
            "obd.oem_hv_battery_min_cell_temperature.value",
            "obd.oem_hv_battery_max_cell_voltage.value",
            "obd.oem_hv_battery_min_cell_voltage.value",
            "obd.oem_hv_battery_measured_energy.value",
            "obd.oem_hv_battery_max_energy.value",
            "obd.oem_hv_battery_lifetime_power_use.value",
            "obd.oem_hv_battery_lifetime_charge_power.value",
            "obd.oem_remaining_distance.value",
            "obd.oem_battery_charge_state.value",
        }

        sensors = create_data_field_sensors(mock_coordinator, "123", available_fields)

        assert len(sensors) == 15
        sensor_types = {type(sensor).__name__ for sensor in sensors}
        assert sensor_types == {
            "HVBatterySocSensor",
            "HVBatteryStateOfHealthSensor",
            "HVBatteryVoltageSensor",
            "HVBatteryCurrentSensor",
            "HVBatteryTemperatureSensor",
            "HVBatteryMaxCellTemperatureSensor",
            "HVBatteryMinCellTemperatureSensor",
            "HVBatteryMaxCellVoltageSensor",
            "HVBatteryMinCellVoltageSensor",
            "HVBatteryEnergySensor",
            "HVBatteryMaxEnergySensor",
            "HVBatteryLifetimeEnergyUsedSensor",
            "HVBatteryLifetimeEnergyChargedSensor",
            "EVRemainingDistanceSensor",
            "HVBatteryChargingStateSensor",
        }

    def test_create_sensors_with_error(self, mock_coordinator, caplog):
        """Test sensor creation handles errors gracefully."""
        # Mock FIELD_ID_TO_SENSOR_CLASS to include a sensor that raises an error
        mock_sensor_class = Mock(side_effect=Exception("Test error"))

        with patch.dict(
            "custom_components.autopi.data_field_sensors.FIELD_ID_TO_SENSOR_CLASS",
            {"test.field": mock_sensor_class},
            clear=False,
        ):
            available_fields = {"test.field", "obd.bat.level"}
            sensors = create_data_field_sensors(mock_coordinator, "123", available_fields)

            # Should still create valid sensors and log error for failed one
            assert len(sensors) == 1  # Only battery sensor created
            assert "Failed to create sensor" in caplog.text


def test_auto_zero_sensor_fields_are_registered(mock_coordinator):
    """Every auto-zero sensor used by the factory has a registered field."""
    sensor_fields = {
        sensor_class(mock_coordinator, "123")._field_id
        for sensor_class in FIELD_ID_TO_SENSOR_CLASS.values()
        if issubclass(sensor_class, AutoPiAutoZeroDataFieldSensor)
    }
    missing_fields = sensor_fields - AUTO_ZERO_METRICS.keys()

    assert not missing_fields, (
        f"Auto-zero sensor fields missing from registry: {sorted(missing_fields)}"
    )


def test_auto_zero_fuel_rate_ecu_stale_reading(mock_coordinator, mock_vehicle):
    """The ECU fuel rate entity publishes zero when enabled and stale."""
    reading = create_data_field(
        "obd.fuel_rate", "value", 1.5, last_update=datetime.now(UTC) - timedelta(hours=2)
    )
    mock_vehicle.data_fields = {reading.field_id: reading}
    mock_coordinator.data = {"123": mock_vehicle}
    mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: True}
    (sensor,) = create_data_field_sensors(mock_coordinator, "123", {reading.field_id})

    with patch(
        "custom_components.autopi.data_field_sensors.get_auto_zero_manager",
        return_value=AutoZeroManager(),
    ):
        assert sensor.native_value == 0
        assert sensor.extra_state_attributes["auto_zero_enabled"] is True
        assert sensor.extra_state_attributes["auto_zero_active"] is True


async def test_zeroed_state_is_restored_from_the_published_attribute(
    mock_coordinator, mock_vehicle
):
    """What a zeroed sensor publishes is what it restores from after a restart."""
    mock_vehicle.data_fields = {}
    mock_coordinator.data = {"123": mock_vehicle}
    mock_coordinator.last_update_success = True
    mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: True}
    manager = AutoZeroManager()
    manager._zeroed_metrics[("123", "std.fuel_used_gps.value")] = datetime.now(UTC)

    with patch(
        "custom_components.autopi.data_field_sensors.get_auto_zero_manager",
        return_value=manager,
    ) as get_manager:
        published = FuelUsedGPSSensor(mock_coordinator, "123").extra_state_attributes
        # Only Home Assistant's state survives this restart, not the manager's state.
        get_manager.return_value = AutoZeroManager()
        restarted = FuelUsedGPSSensor(mock_coordinator, "123")
        restarted.async_get_last_state = AsyncMock(
            return_value=State("sensor.fuel_used", "0", published)
        )
        await restarted.async_added_to_hass()

        assert restarted.available is True
        assert restarted.native_value == 0
        assert restarted.extra_state_attributes["auto_zero_active"] is True

        mock_coordinator.last_update_success = False
        assert restarted.available is False
        mock_coordinator.last_update_success = True

        reading = create_data_field("std.fuel_used_gps", "value", 3.5)
        mock_vehicle.data_fields = {reading.field_id: reading}
        assert restarted.available is True
        assert restarted.native_value == 3.5
        assert restarted.extra_state_attributes["auto_zero_active"] is False

        mock_vehicle.data_fields = {}
        with patch("custom_components.autopi.data_field_sensors.datetime") as clock:
            clock.now.return_value = reading.last_update + timedelta(days=7)
            assert restarted.available is False
            assert restarted.native_value is None


async def test_zeroed_state_is_restored_from_manager_storage(
    hass, hass_storage, mock_coordinator, mock_vehicle
):
    """Publish the stored zero until fresh telemetry replaces it."""
    mock_coordinator.data = {"123": mock_vehicle}
    mock_coordinator.last_update_success = True
    mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: True}
    zeroed_at = datetime.now(UTC).isoformat()
    hass_storage["autopi_auto_zero"] = {
        "version": 1,
        "data": {
            "zeroed_metrics": [
                {"vehicle_id": vehicle, "field_id": field, "zeroed_at": zeroed_at}
                for vehicle, field in (
                    ("123", "std.fuel_used_gps.value"),
                    ("456", "std.fuel_used_gps.value"),
                    ("123", "obd.rpm.value"),
                )
            ]
        },
    }
    manager = AutoZeroManager()
    await manager.async_initialize(hass)

    with patch(
        "custom_components.autopi.data_field_sensors.get_auto_zero_manager",
        return_value=manager,
    ):
        restarted = FuelUsedGPSSensor(mock_coordinator, "123")
        restarted.async_get_last_state = AsyncMock(return_value=State("sensor.fuel_used", "7.5"))
        await restarted.async_added_to_hass()

        assert restarted.native_value == 0
        assert restarted.available is True

        mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: False}
        assert restarted.available is False
        mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: True}

        reading = create_data_field("std.fuel_used_gps", "value", 3.5)
        mock_vehicle.data_fields = {reading.field_id: reading}
        assert restarted.available is True
        assert restarted.native_value == 3.5
        assert restarted.extra_state_attributes["auto_zero_active"] is False
        await hass.async_block_till_done()

        mock_vehicle.data_fields = {}
        with patch("custom_components.autopi.data_field_sensors.datetime") as clock:
            clock.now.return_value = reading.last_update + timedelta(days=7)
            assert restarted.available is False
            assert restarted.native_value is None


@pytest.mark.parametrize("marker_source", ["home_assistant", "manager"])
async def test_saved_zero_is_inactive_when_auto_zero_is_disabled(
    marker_source, mock_coordinator, mock_vehicle
):
    """A stored marker must not publish a zero or mark a real reading as zeroed."""
    mock_coordinator.data = {"123": mock_vehicle}
    mock_coordinator.last_update_success = True
    mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: False}
    manager = AutoZeroManager()
    last_state = None
    if marker_source == "home_assistant":
        last_state = State("sensor.fuel_used", "0", {"auto_zero_active": True})
    else:
        stale_reading = create_data_field(
            "std.fuel_used_gps", "value", 7.5, last_update=datetime.now(UTC) - timedelta(hours=2)
        )
        manager.should_zero_metric("123", stale_reading.field_id, stale_reading, True)

    with patch(
        "custom_components.autopi.data_field_sensors.get_auto_zero_manager",
        return_value=manager,
    ):
        restarted = FuelUsedGPSSensor(mock_coordinator, "123")
        restarted.async_get_last_state = AsyncMock(return_value=last_state)
        await restarted.async_added_to_hass()

        assert restarted.available is False
        assert restarted.native_value is None

        reading = create_data_field("std.fuel_used_gps", "value", 3.5)
        mock_vehicle.data_fields = {reading.field_id: reading}
        assert restarted.available is True
        assert restarted.native_value == 3.5
        published = restarted.extra_state_attributes
        assert published["auto_zero_active"] is False
        assert "auto_zero_last_zeroed" not in published


async def test_nonzero_state_does_not_make_sensor_available(mock_coordinator, mock_vehicle):
    """An ordinary restored reading must not make missing telemetry available."""
    mock_coordinator.data = {"123": mock_vehicle}
    mock_coordinator.last_update_success = True
    mock_coordinator.config_entry.options = {CONF_AUTO_ZERO_ENABLED: True}
    restarted = FuelUsedGPSSensor(mock_coordinator, "123")
    restarted.async_get_last_state = AsyncMock(return_value=State("sensor.fuel_used", "3.5"))

    await restarted.async_added_to_hass()

    assert restarted.available is False
