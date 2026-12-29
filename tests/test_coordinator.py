"""Tests for AutoPi data update coordinators."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_UNKNOWN
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.autopi.const import CONF_SELECTED_VEHICLES, DOMAIN
from custom_components.autopi.coordinator import (
    ENDPOINT_KEY_MOST_RECENT_POSITIONS,
    ENDPOINT_KEY_OBD_DTCS,
    ENDPOINT_KEY_RECENT_STATS,
    ENDPOINT_KEY_TRIPS,
    AutoPiDataUpdateCoordinator,
    AutoPiPositionCoordinator,
    AutoPiTripCoordinator,
)
from custom_components.autopi.data_field_sensors import AutoPiDataFieldSensor
from custom_components.autopi.exceptions import (
    AutoPiAPIError,
    AutoPiAuthenticationError,
    AutoPiConnectionError,
    AutoPiTimeoutError,
)
from custom_components.autopi.types import (
    AutoPiTrip,
    AutoPiVehicle,
    DataFieldValue,
    DtcEntry,
    RfidEvent,
)


@contextmanager
def patch_autopi_dependencies(mock_client):
    """Patch all AutoPi dependencies for testing."""
    with (
        patch(
            "custom_components.autopi.coordinator.AutoPiClient",
            return_value=mock_client,
        ),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
        patch("custom_components.autopi.coordinator.dr.async_get") as mock_dr,
        patch(
            "custom_components.autopi.coordinator.dr.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        mock_dr.return_value.async_get_device_by_identifier.return_value = None
        yield


@pytest.fixture
def mock_hass():
    """Create a mock Home Assistant instance."""
    hass = Mock()
    hass.data = {}  # Initialize as empty dict for proper iteration
    hass.config_entries = Mock()
    hass.config_entries.async_reload = AsyncMock()
    hass.config_entries.flow = Mock()
    hass.config_entries.flow.async_init = AsyncMock()
    hass.config_entries.async_update_entry = Mock()
    hass.bus = Mock()
    hass.bus.async_fire = Mock()
    hass.loop = Mock()
    hass.loop.time = Mock(return_value=0)
    hass.bus = Mock()
    hass.bus.async_fire = Mock()
    hass.data = {}
    # Add helpers for device/entity registry
    hass.helpers = Mock()
    return hass


@pytest.fixture
def mock_config_entry():
    """Create a mock config entry."""
    entry = Mock()
    entry.entry_id = "test_entry"
    entry.data = {
        "api_key": "test_key",
        "base_url": "https://api.autopi.io",
        "selected_vehicles": ["123", "456"],
    }
    entry.options = {"discovery_enabled": True}
    entry.async_start_reauth = Mock()
    entry.async_update_entry = Mock()
    return entry


@pytest.fixture
def mock_client():
    """Create a mock AutoPi client."""
    client = Mock()
    client.get_vehicles = AsyncMock()
    client.get_data_fields = AsyncMock()
    client.get_fleet_alerts = AsyncMock(return_value=(0, []))
    client.get_vehicle_alerts = AsyncMock(return_value={"count": 0, "results": []})
    client.get_charging_sessions = AsyncMock(return_value=[])
    client.get_diagnostics = AsyncMock(return_value={"count": 0, "results": []})
    client.get_obd_dtcs = AsyncMock(return_value=[])
    client.get_geofence_summary = AsyncMock(
        return_value={"counts": {"locations": 0, "geofences": 0}, "results": []}
    )
    client.get_fleet_vehicle_summary = AsyncMock(return_value=None)
    client.get_events_histogram = AsyncMock(return_value=[])
    client.get_simplified_events = AsyncMock(return_value=[])
    client.get_rfid_events = AsyncMock(return_value=[])
    client.get_recent_stats = AsyncMock(return_value=[])
    client.get_most_recent_positions = AsyncMock(return_value=[])
    client.get_device_events = AsyncMock(return_value=[])
    client.close = AsyncMock()
    return client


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


@pytest.fixture
def mock_base_coordinator(mock_hass, mock_config_entry, mock_client):
    """Create a mock base coordinator."""
    coordinator = Mock()
    coordinator.data = {}
    coordinator._client = mock_client
    coordinator._selected_vehicles = {"123", "456"}
    return coordinator


class TestAutoPiDataUpdateCoordinator:
    """Test the main data update coordinator."""

    @pytest.mark.asyncio
    async def test_coordinator_initialization(self, mock_hass, mock_config_entry):
        """Test coordinator initialization."""
        coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

        assert coordinator.name == f"autopi_{mock_config_entry.entry_id}"
        assert coordinator.update_interval == timedelta(seconds=60)
        assert coordinator._client is None  # Client not created yet
        assert coordinator._selected_vehicles == {"123", "456"}

    @pytest.mark.asyncio
    async def test_fetch_data_success(
        self, mock_hass, mock_config_entry, mock_client, mock_vehicle
    ):
        """Test successful data fetching."""
        with patch_autopi_dependencies(mock_client):
            mock_client.get_vehicles.return_value = [mock_vehicle]
            mock_client.get_fleet_alerts.return_value = (0, [])
            mock_client.get_device_events.return_value = []

            coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

            data = await coordinator._async_update_data()

            assert "123" in data
            assert data["123"] == mock_vehicle
            mock_client.get_vehicles.assert_called_once()

    async def test_base_update_fires_new_rfid_events(self, hass, mock_client):
        """The initial RFID page sets the cursor; the next page fires only new events."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = []
        historical = RfidEvent(datetime(2026, 1, 1, tzinfo=UTC), "old", None, None, None)
        current = replace(
            historical, timestamp=historical.timestamp + timedelta(seconds=1), status="new"
        )
        mock_client.get_rfid_events.side_effect = [[historical], [current, historical]]
        events = async_capture_events(hass, f"{DOMAIN}_rfid_event")

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()
            await hass.async_block_till_done()
            assert events == []

            await coordinator.async_refresh()
            await hass.async_block_till_done()

        assert coordinator.last_update_success is True
        assert [(event.data["timestamp"], event.data["status"]) for event in events] == [
            (current.timestamp.isoformat(), "new"),
        ]

    async def test_december_charging_session_is_visible_in_january(
        self, hass, mock_client, mock_vehicle
    ):
        """A fresh January update still shows the latest charge from December."""
        from custom_components.autopi.binary_sensor import ChargingInProgressBinarySensor
        from custom_components.autopi.sensor import AutoPiLastChargeDurationSensor
        from custom_components.autopi.types import ChargingSession

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        december_start = datetime(2026, 12, 30, 20, tzinfo=UTC)
        december_session = ChargingSession(
            start=december_start,
            end=december_start + timedelta(hours=1),
            duration_seconds=3600,
            state="completed",
            start_tag=None,
            end_tag=None,
        )

        async def get_sessions(_vehicle_id, _start_tags, _end_tags, from_utc, to_utc):
            if datetime.fromisoformat(from_utc) <= december_start <= datetime.fromisoformat(to_utc):
                return [december_session]
            return []

        mock_client.get_charging_sessions.side_effect = get_sessions
        with (
            patch_autopi_dependencies(mock_client),
            patch("custom_components.autopi.coordinator.datetime", wraps=datetime) as clock,
        ):
            clock.now.return_value = datetime(2027, 1, 2, 12, tzinfo=UTC)
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()

        assert coordinator.last_update_success is True
        vehicle_id = str(mock_vehicle.id)
        duration = AutoPiLastChargeDurationSensor(coordinator, vehicle_id)
        charging = ChargingInProgressBinarySensor(coordinator, vehicle_id)
        assert duration.native_value == 3600, "December charge duration should remain visible"
        assert charging.is_on is False

    @pytest.mark.asyncio
    async def test_fetch_data_filters_vehicles(self, mock_hass, mock_config_entry, mock_client):
        """Test that only selected vehicles are included."""
        with patch_autopi_dependencies(mock_client):
            vehicle1 = AutoPiVehicle(
                id=123,
                name="Vehicle 1",
                license_plate="ABC123",
                vin="123",
                year=2020,
                type="ICE",
                battery_voltage=12,
                devices=[],
                make_id=1,
                model_id=1,
                position=None,
                data_fields={},
            )
            vehicle2 = AutoPiVehicle(
                id=456,
                name="Vehicle 2",
                license_plate="DEF456",
                vin="456",
                year=2021,
                type="ICE",
                battery_voltage=12,
                devices=[],
                make_id=1,
                model_id=1,
                position=None,
                data_fields={},
            )
            vehicle3 = AutoPiVehicle(
                id=789,
                name="Vehicle 3",
                license_plate="GHI789",
                vin="789",
                year=2022,
                type="ICE",
                battery_voltage=12,
                devices=[],
                make_id=1,
                model_id=1,
                position=None,
                data_fields={},
            )

            mock_client.get_vehicles.return_value = [vehicle1, vehicle2, vehicle3]
            mock_client.get_fleet_alerts.return_value = (0, [])
            mock_client.get_device_events.return_value = []

            coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

            data = await coordinator._async_update_data()

            assert "123" in data
            assert "456" in data
            assert "789" not in data

    @pytest.mark.asyncio
    async def test_fetch_data_auth_error(self, mock_hass, mock_config_entry, mock_client):
        """Test authentication error handling."""
        with patch_autopi_dependencies(mock_client):
            mock_client.get_vehicles.side_effect = AutoPiAuthenticationError("Invalid API key")

            coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

            with pytest.raises(ConfigEntryAuthFailed) as exc_info:
                await coordinator._async_update_data()

            assert "Authentication failed" in str(exc_info.value)
            mock_config_entry.async_start_reauth.assert_not_called()

    async def test_auth_failure_stops_polling_and_starts_reauth(self, hass, mock_client):
        """The coordinator hands auth failures to Home Assistant."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={"api_key": "test_key", "selected_vehicles": []},
        )
        entry.add_to_hass(hass)
        # Load the integration's config flow before the coordinator refresh.
        await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        for flow in list(hass.config_entries.flow.async_progress_by_handler(DOMAIN)):
            hass.config_entries.flow.async_abort(flow["flow_id"])

        mock_client.get_vehicles.side_effect = AutoPiAuthenticationError("Invalid API key")
        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            remove_listener = coordinator.async_add_listener(Mock())
            try:
                await coordinator.async_refresh()
                await hass.async_block_till_done()
                assert not coordinator.last_update_success
                flows = list(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))
                assert len(flows) == 1
                assert flows[0]["step_id"] == "reauth_confirm"
                # This coordinator always sets an interval, though HA's base allows None.
                async_fire_time_changed(
                    hass,
                    datetime.now(UTC) + coordinator.update_interval * 2,  # ty: ignore[unsupported-operator]
                )
                await hass.async_block_till_done()
                assert mock_client.get_vehicles.await_count == 1
                assert isinstance(coordinator.last_exception, ConfigEntryAuthFailed)
                assert list(entry.async_get_active_flows(hass, {SOURCE_REAUTH})) == flows
            finally:
                remove_listener()
                await coordinator.async_shutdown()

    @pytest.mark.asyncio
    async def test_fetch_data_connection_error(self, mock_hass, mock_config_entry, mock_client):
        """Test connection error handling."""
        with patch_autopi_dependencies(mock_client):
            mock_client.get_vehicles.side_effect = AutoPiConnectionError("Connection failed")

            coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

            with pytest.raises(UpdateFailed) as exc_info:
                await coordinator._async_update_data()

            assert "Failed to connect" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_update_interval_from_options(self, mock_hass, mock_config_entry):
        """Test update interval from options."""
        mock_config_entry.options = {"update_interval_medium": 10}

        coordinator = AutoPiDataUpdateCoordinator(mock_hass, mock_config_entry)

        assert coordinator.update_interval == timedelta(seconds=60)  # 1 minute (fast interval)


class TestAutoPiPositionCoordinator:
    """Test the position data update coordinator."""

    @pytest.mark.asyncio
    async def test_position_coordinator_initialization(
        self, mock_hass, mock_config_entry, mock_client, mock_base_coordinator
    ):
        """Test position coordinator initialization."""
        coordinator = AutoPiPositionCoordinator(mock_hass, mock_config_entry, mock_base_coordinator)

        assert coordinator.name == f"autopi_{mock_config_entry.entry_id}"
        assert coordinator.update_interval == timedelta(seconds=60)  # Default 1 minute

    @pytest.mark.asyncio
    async def test_fetch_position_data_success(
        self,
        mock_hass,
        mock_config_entry,
        mock_client,
        mock_vehicle,
        mock_base_coordinator,
    ):
        """Test successful position data fetching."""
        mock_base_coordinator.data = {"123": mock_vehicle}

        with patch_autopi_dependencies(mock_client):
            # Mock data fields response
            data_fields = {
                "track.pos.loc": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="loc",
                    frequency=1.0,
                    value_type="dict",
                    title="Location",
                    last_seen=datetime.now(UTC),
                    last_value={"lat": 51.264327, "lon": -1.085937},
                    description="GPS location",
                    last_update=datetime.now(UTC),
                ),
                "track.pos.alt": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="alt",
                    frequency=1.0,
                    value_type="int",
                    title="Altitude",
                    last_seen=datetime.now(UTC),
                    last_value=150,
                    description="GPS altitude",
                    last_update=datetime.now(UTC),
                ),
            }
            mock_client.get_data_fields.return_value = data_fields

            # Mock hass.data to avoid TypeErrors
            mock_hass.data = {DOMAIN: {}}

            coordinator = AutoPiPositionCoordinator(
                mock_hass, mock_config_entry, mock_base_coordinator
            )

            data = await coordinator._async_update_data()

            assert "123" in data
            vehicle = data["123"]
            assert vehicle.data_fields == data_fields

            # Verify position was extracted from data fields
            assert vehicle.position is not None
            assert vehicle.position.latitude == 51.264327
            assert vehicle.position.longitude == -1.085937
            assert vehicle.position.altitude == 150

    @pytest.mark.asyncio
    async def test_fetch_position_data_partial_fields(
        self,
        mock_hass,
        mock_config_entry,
        mock_client,
        mock_vehicle,
        mock_base_coordinator,
    ):
        """Test handling partial position data fields."""
        mock_base_coordinator.data = {"123": mock_vehicle}

        with patch_autopi_dependencies(mock_client):
            # Mock hass.data to avoid TypeErrors
            mock_hass.data = {DOMAIN: {}}

            # Only location field available
            data_fields = {
                "track.pos.loc": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="loc",
                    frequency=1.0,
                    value_type="dict",
                    title="Location",
                    last_seen=datetime.now(UTC),
                    last_value={"lat": 51.264327, "lon": -1.085937},
                    description="GPS location",
                    last_update=datetime.now(UTC),
                ),
            }
            mock_client.get_data_fields.return_value = data_fields

            coordinator = AutoPiPositionCoordinator(
                mock_hass, mock_config_entry, mock_base_coordinator
            )

            data = await coordinator._async_update_data()

            vehicle = data["123"]
            # Coordinator requires both location AND altitude to create position
            assert vehicle.position is None
            assert vehicle.data_fields == data_fields

    @pytest.mark.asyncio
    async def test_fetch_position_data_no_devices(
        self, mock_hass, mock_config_entry, mock_client, mock_base_coordinator
    ):
        """Test handling vehicles with no devices."""
        vehicle_no_devices = AutoPiVehicle(
            id=123,
            name="Test Vehicle",
            license_plate="ABC123",
            vin="1234567890",
            year=2020,
            type="ICE",
            battery_voltage=12,
            devices=[],  # No devices
            make_id=1,
            model_id=1,
            position=None,
            data_fields={},
        )

        mock_base_coordinator.data = {"123": vehicle_no_devices}

        with patch_autopi_dependencies(mock_client):
            # Mock hass.data to avoid TypeErrors
            mock_hass.data = {DOMAIN: {}}

            coordinator = AutoPiPositionCoordinator(
                mock_hass, mock_config_entry, mock_base_coordinator
            )

            data = await coordinator._async_update_data()

            # Vehicle should still be in data but without data fields
            assert "123" in data
            assert data["123"].data_fields == {}
            mock_client.get_data_fields.assert_not_called()

    @pytest.mark.asyncio
    async def test_fetch_position_data_api_error(
        self,
        mock_hass,
        mock_config_entry,
        mock_client,
        mock_vehicle,
        mock_base_coordinator,
    ):
        """Test handling API errors when fetching data fields."""
        mock_base_coordinator.data = {"123": mock_vehicle}

        with patch_autopi_dependencies(mock_client):
            mock_client.get_data_fields.side_effect = Exception("API error")

            # Mock hass.data to avoid TypeErrors
            mock_hass.data = {DOMAIN: {}}

            coordinator = AutoPiPositionCoordinator(
                mock_hass, mock_config_entry, mock_base_coordinator
            )

            # Should raise UpdateFailed on API error
            with pytest.raises(UpdateFailed, match="Failed to fetch data fields"):
                await coordinator._async_update_data()

    @pytest.mark.asyncio
    async def test_position_update_interval_from_options(
        self, mock_hass, mock_config_entry, mock_client, mock_base_coordinator
    ):
        """Test position update interval from options."""
        mock_config_entry.options = {"update_interval_fast": 5}

        coordinator = AutoPiPositionCoordinator(mock_hass, mock_config_entry, mock_base_coordinator)

        assert coordinator.update_interval == timedelta(seconds=300)  # 5 minutes

    @pytest.mark.asyncio
    async def test_position_data_timestamp_parsing(
        self,
        mock_hass,
        mock_config_entry,
        mock_client,
        mock_vehicle,
        mock_base_coordinator,
    ):
        """Test parsing of timestamp from position data."""
        mock_base_coordinator.data = {"123": mock_vehicle}

        with patch_autopi_dependencies(mock_client):
            data_fields = {
                "track.pos.loc": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="loc",
                    frequency=1.0,
                    value_type="dict",
                    title="Location",
                    last_seen=datetime.now(UTC),
                    last_value={"lat": 51.264327, "lon": -1.085937},
                    description="GPS location",
                    last_update=datetime.now(UTC),
                ),
                "track.pos.alt": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="alt",
                    frequency=1.0,
                    value_type="int",
                    title="Altitude",
                    last_seen=datetime.now(UTC),
                    last_value=150,
                    description="GPS altitude",
                    last_update=datetime.now(UTC),
                ),
                "track.pos.utc": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="utc",
                    frequency=1.0,
                    value_type="str",
                    title="UTC Time",
                    last_seen=datetime.now(UTC),
                    last_value="2024-01-20T10:30:00.000000+00:00",
                    description="GPS UTC time",
                    last_update=datetime.now(UTC),
                ),
            }
            mock_client.get_data_fields.return_value = data_fields

            # Mock hass.data to avoid TypeErrors
            mock_hass.data = {DOMAIN: {}}

            coordinator = AutoPiPositionCoordinator(
                mock_hass, mock_config_entry, mock_base_coordinator
            )

            data = await coordinator._async_update_data()

            vehicle = data["123"]
            assert vehicle.position is not None
            assert vehicle.position.timestamp is not None
            # The timestamp should come from loc_field.last_seen which is datetime.now()
            # So we just check that it exists and is recent
            from datetime import timedelta

            assert abs(vehicle.position.timestamp - datetime.now(UTC)) < timedelta(seconds=5)


@pytest.mark.asyncio
async def test_all_vehicles_entry_offers_only_vehicles_without_entities(
    hass, mock_client, mock_vehicle
):
    """No selection covers the account (issue #727), so nothing already loaded is new.

    A vehicle that appears after the first fetch has no entities yet, so it is
    still offered: confirming it reloads the entry.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
    entry.add_to_hass(hass)
    later = replace(mock_vehicle, id=789, name="Later Vehicle")
    mock_client.get_vehicles.return_value = [mock_vehicle]

    with (
        patch_autopi_dependencies(mock_client),
        patch.object(hass.config_entries.flow, "async_init", AsyncMock()) as init,
    ):
        coordinator = AutoPiDataUpdateCoordinator(hass, entry)
        await coordinator._async_update_data()
        assert init.await_count == 0

        mock_client.get_vehicles.return_value = [mock_vehicle, later]
        await coordinator._async_update_data()
        await coordinator._async_update_data()

    assert [call.kwargs["data"]["vehicle_id"] for call in init.await_args_list] == ["789"]


@pytest.mark.parametrize(
    ("select_vehicles", "empty_response"),
    [(False, False), (False, True), (True, False), (True, True)],
    ids=["all-drop", "all-empty", "selected-drop", "selected-empty"],
)
async def test_vehicle_refresh_removes_only_stale_devices(
    hass, mock_client, mock_vehicle, select_vehicles, empty_response
):
    """Confirmed absence removes only this entry's missing vehicles; empty lists remove none."""
    kept = replace(mock_vehicle, id=789, name="Kept Vehicle", devices=[])
    mock_client.get_vehicles.return_value = [mock_vehicle, kept]
    mock_client.get_data_fields.return_value = {}
    mock_client.get_trips = AsyncMock(return_value=(0, []))
    mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
    data: dict[str, str | list[str]] = {"api_key": "test_key"}
    if select_vehicles:
        data[CONF_SELECTED_VEHICLES] = [str(mock_vehicle.id), str(kept.id)]
    entry = MockConfigEntry(domain=DOMAIN, data=data, minor_version=2)
    entry.add_to_hass(hass)

    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    other_entry = MockConfigEntry(domain=DOMAIN)
    other_entry.add_to_hass(hass)
    identifier = (DOMAIN, f"vehicle_{mock_vehicle.id}")
    other_device = devices.async_get_or_create(
        config_entry_id=other_entry.entry_id, identifiers={identifier}
    )
    other_entity = entities.async_get_or_create(
        "sensor", DOMAIN, "other_vehicle", config_entry=other_entry, device_id=other_device.id
    )

    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        stale = devices.async_get_device_by_identifier(identifier, entry.entry_id)
        assert stale is not None
        device_ids = {
            device.id for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
        }
        registered = er.async_entries_for_config_entry(entities, entry.entry_id)
        stale_entities = {entity.entity_id for entity in registered if entity.device_id == stale.id}
        assert stale_entities

        mock_client.get_vehicles.return_value = [] if empty_response else [kept]
        now = datetime.now(UTC)
        for minute in (1, 2, 3):
            async_fire_time_changed(hass, now + timedelta(minutes=minute))
            await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_client.get_vehicles.await_count >= 4

    if empty_response:
        assert devices.async_get(stale.id) is not None
    else:
        assert devices.async_get(stale.id) is None, "Missing vehicle device still registered"
        device_ids.remove(stale.id)
    assert {
        device.id for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
    } == device_ids
    assert {
        entity.entity_id for entity in er.async_entries_for_config_entry(entities, entry.entry_id)
    } == {
        entity.entity_id
        for entity in registered
        if empty_response or entity.entity_id not in stale_entities
    }
    assert devices.async_get(other_device.id) is not None
    assert entities.async_get(other_entity.entity_id) == other_entity
    if select_vehicles:
        expected_selected = (
            {str(mock_vehicle.id), str(kept.id)} if empty_response else {str(kept.id)}
        )
        assert set(entry.data[CONF_SELECTED_VEHICLES]) == expected_selected
    else:
        assert CONF_SELECTED_VEHICLES not in entry.data


def _make_trip_payload(
    trip_id: str, vehicle_id: int, distance_km: float, duration: str = "00:30:00"
) -> dict[str, object]:
    """Build a synthetic TripData payload for coordinator tests."""
    return {
        "id": trip_id,
        "start_time_utc": "2026-01-01T10:00:00Z",
        "end_time_utc": "2026-01-01T10:30:00Z",
        "start_position_lat": "51.1",
        "start_position_lng": "-1.1",
        "start_position_display": None,
        "end_position_lat": "51.2",
        "end_position_lng": "-1.2",
        "end_position_display": None,
        "vehicle": vehicle_id,
        "duration": duration,
        "distanceKm": distance_km,
        "tag": "",
        "last_recalc": "2026-01-01T10:31:00Z",
        "state": "COMPLETED",
    }


def _make_trip(
    trip_id: str, vehicle_id: int, distance_km: float, duration_seconds: int = 1800
) -> AutoPiTrip:
    """Build a synthetic AutoPiTrip object."""
    return AutoPiTrip(
        trip_id=trip_id,
        start_time=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 10, 30, tzinfo=UTC),
        start_lat=51.1,
        start_lng=-1.1,
        start_address=None,
        end_lat=51.2,
        end_lng=-1.2,
        end_address=None,
        vehicle_id=vehicle_id,
        duration_seconds=duration_seconds,
        distance_km=distance_km,
        state="COMPLETED",
    )


_TRANSIENT_ERRORS = [
    pytest.param(AutoPiAPIError("Server error", status_code=500), id="api-500"),
    pytest.param(AutoPiConnectionError("Connection lost"), id="connection"),
    pytest.param(AutoPiTimeoutError("Request timed out"), id="timeout"),
]


class TestAutoPiTripCoordinatorFailures:
    """Regression tests for issue #760 trip coordinator failure handling."""

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_trip_failure_retains_last_values_and_updates_unaffected_vehicle(
        self, hass, mock_client, mock_vehicle, error
    ):
        """A transient error for one vehicle keeps its trip totals while others update."""
        second_vehicle = replace(mock_vehicle, id=456, name="Second Vehicle", devices=["device2"])
        mock_client.get_vehicles.return_value = [mock_vehicle, second_vehicle]
        mock_client.get_data_fields.return_value = {}

        trip_v1_initial = _make_trip("trip-v1-1", mock_vehicle.id, 42.5, 1800)
        trip_v1_recovered = _make_trip("trip-v1-2", mock_vehicle.id, 13.0, 900)
        trip_v2_initial = _make_trip("trip-v2-1", second_vehicle.id, 10.0, 600)
        trip_v2_updated = _make_trip("trip-v2-2", second_vehicle.id, 8.0, 600)

        fail_v1 = False
        recovered_v1 = False

        async def get_trips(vehicle_id, device_id=None, page_size=1, page=1):
            if vehicle_id == mock_vehicle.id:
                if fail_v1:
                    raise error
                if recovered_v1:
                    return (6, [trip_v1_recovered])
                return (5, [trip_v1_initial])
            if fail_v1:
                return (3, [trip_v2_updated])
            return (2, [trip_v2_initial])

        async def get_trips_page(vehicle_id, device_id=None, limit=500, offset=0):
            if vehicle_id == mock_vehicle.id:
                if recovered_v1:
                    return {
                        "count": 2,
                        "results": [
                            _make_trip_payload("trip-v1-1", vehicle_id, 42.5),
                            _make_trip_payload("trip-v1-2", vehicle_id, 13.0, "00:15:00"),
                        ],
                    }
                return {"count": 1, "results": [_make_trip_payload("trip-v1-1", vehicle_id, 42.5)]}
            if fail_v1:
                return {
                    "count": 2,
                    "results": [
                        _make_trip_payload("trip-v2-1", vehicle_id, 10.0, "00:10:00"),
                        _make_trip_payload("trip-v2-2", vehicle_id, 8.0, "00:10:00"),
                    ],
                }
            return {
                "count": 1,
                "results": [_make_trip_payload("trip-v2-1", vehicle_id, 10.0, "00:10:00")],
            }

        mock_client.get_trips = AsyncMock(side_effect=get_trips)
        mock_client.get_trips_page = AsyncMock(side_effect=get_trips_page)

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            entities = er.async_get(hass)
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            v1_count_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_trip_count"]
            v1_dist_id = by_unique[
                f"{entry.entry_id}_vehicle_{mock_vehicle.id}_trip_distance_total"
            ]
            v2_count_id = by_unique[f"{entry.entry_id}_vehicle_{second_vehicle.id}_trip_count"]
            v2_dist_id = by_unique[
                f"{entry.entry_id}_vehicle_{second_vehicle.id}_trip_distance_total"
            ]

            assert hass.states.get(v1_count_id).state == "5"
            assert hass.states.get(v1_dist_id).state == "42.5"
            assert hass.states.get(v2_count_id).state == "2"
            assert hass.states.get(v2_dist_id).state == "10.0"

            # Vehicle 1 fails transiently while vehicle 2 updates.
            fail_v1 = True
            await entry.runtime_data.trip_coordinator.async_refresh()
            await hass.async_block_till_done()

            assert entry.runtime_data.trip_coordinator.last_update_success is True
            assert hass.states.get(v1_count_id).state == "5"
            assert hass.states.get(v1_dist_id).state == "42.5"
            assert hass.states.get(v2_count_id).state == "3"
            assert hass.states.get(v2_dist_id).state == "18.0"

            # Vehicle 1 recovers and publishes fresh values.
            fail_v1 = False
            recovered_v1 = True
            await entry.runtime_data.trip_coordinator.async_refresh()
            await hass.async_block_till_done()

            assert hass.states.get(v1_count_id).state == "6"
            assert hass.states.get(v1_dist_id).state == "55.5"

    async def test_trip_totals_failure_after_get_trips_success_retains_last_values(
        self, hass, mock_client, mock_vehicle
    ):
        """A failure while paginating trip totals does not reset lifetime distance to zero."""
        second_vehicle = replace(mock_vehicle, id=456, name="Second Vehicle", devices=["device2"])
        mock_client.get_vehicles.return_value = [mock_vehicle, second_vehicle]
        mock_client.get_data_fields.return_value = {}

        trip_v1_1 = _make_trip("trip-v1-1", mock_vehicle.id, 42.5, 1800)
        trip_v1_2 = _make_trip("trip-v1-2", mock_vehicle.id, 13.0, 900)
        trip_v2_1 = _make_trip("trip-v2-1", second_vehicle.id, 10.0, 600)

        phase = "initial"

        async def get_trips(vehicle_id, device_id=None, page_size=1, page=1):
            if vehicle_id == mock_vehicle.id:
                if phase == "initial":
                    return (5, [trip_v1_1])
                return (6, [trip_v1_2])
            return (2, [trip_v2_1])

        async def get_trips_page(vehicle_id, device_id=None, limit=500, offset=0):
            if vehicle_id == mock_vehicle.id:
                if phase == "totals_fail":
                    raise AutoPiConnectionError("Pagination timed out")
                if phase == "recovered":
                    return {
                        "count": 2,
                        "results": [
                            _make_trip_payload("trip-v1-1", vehicle_id, 42.5),
                            _make_trip_payload("trip-v1-2", vehicle_id, 13.0, "00:15:00"),
                        ],
                    }
                return {"count": 1, "results": [_make_trip_payload("trip-v1-1", vehicle_id, 42.5)]}
            return {
                "count": 1,
                "results": [_make_trip_payload("trip-v2-1", vehicle_id, 10.0, "00:10:00")],
            }

        mock_client.get_trips = AsyncMock(side_effect=get_trips)
        mock_client.get_trips_page = AsyncMock(side_effect=get_trips_page)

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            trip_coord = entry.runtime_data.trip_coordinator
            assert trip_coord.data["123"].trip_count == 5
            assert trip_coord.data["123"].total_distance_km == 42.5

            phase = "totals_fail"
            await trip_coord.async_refresh()
            await hass.async_block_till_done()

            assert trip_coord.last_update_success is True
            assert trip_coord.data["123"].trip_count == 5
            assert trip_coord.data["123"].total_distance_km == 42.5

            phase = "recovered"
            await trip_coord.async_refresh()
            await hass.async_block_till_done()

            assert trip_coord.data["123"].trip_count == 6
            assert trip_coord.data["123"].total_distance_km == 55.5

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_trip_all_vehicles_fail_after_success_marks_unavailable_without_zeroing(
        self, hass, mock_client, mock_vehicle, error
    ):
        """When every vehicle fails after a prior read, mark unavailable and keep stored totals."""
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        trip_1 = _make_trip("trip-1", mock_vehicle.id, 42.5, 1800)
        trip_2 = _make_trip("trip-2", mock_vehicle.id, 10.0, 600)
        mock_client.get_trips = AsyncMock(return_value=(5, [trip_1]))
        mock_client.get_trips_page = AsyncMock(
            return_value={
                "count": 1,
                "results": [_make_trip_payload("trip-1", mock_vehicle.id, 42.5)],
            }
        )

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            entities = er.async_get(hass)
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            count_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_trip_count"]
            dist_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_trip_distance_total"]
            assert hass.states.get(count_id).state == "5"
            assert hass.states.get(dist_id).state == "42.5"

            mock_client.get_trips.side_effect = error
            trip_coord = entry.runtime_data.trip_coordinator
            await trip_coord.async_refresh()
            await hass.async_block_till_done()

            assert trip_coord.last_update_success is False
            assert trip_coord.data["123"].trip_count == 5
            assert trip_coord.data["123"].total_distance_km == 42.5
            assert hass.states.get(count_id).state == "unavailable"
            assert hass.states.get(dist_id).state == "unavailable"

            mock_client.get_trips.side_effect = None
            mock_client.get_trips.return_value = (6, [trip_2])
            mock_client.get_trips_page.return_value = {
                "count": 2,
                "results": [
                    _make_trip_payload("trip-1", mock_vehicle.id, 42.5),
                    _make_trip_payload("trip-2", mock_vehicle.id, 10.0),
                ],
            }
            await trip_coord.async_refresh()
            await hass.async_block_till_done()

            assert trip_coord.last_update_success is True
            assert hass.states.get(count_id).state == "6"
            assert hass.states.get(dist_id).state == "52.5"

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_trip_first_failure_does_not_fabricate_zero(
        self, hass, mock_client, mock_vehicle, error
    ):
        """A first failure for a vehicle never fabricates a zero trip count or distance."""
        second_vehicle = replace(mock_vehicle, id=456, name="Second Vehicle", devices=["device2"])
        mock_client.get_vehicles.return_value = [mock_vehicle, second_vehicle]
        mock_client.get_data_fields.return_value = {}

        trip_v1 = _make_trip("trip-v1-1", mock_vehicle.id, 15.0, 900)
        trip_v2 = _make_trip("trip-v2-1", second_vehicle.id, 20.0, 1200)

        v1_should_fail = True

        async def get_trips(vehicle_id, device_id=None, page_size=1, page=1):
            if vehicle_id == mock_vehicle.id:
                if v1_should_fail:
                    raise error
                return (1, [trip_v1])
            return (2, [trip_v2])

        async def get_trips_page(vehicle_id, device_id=None, limit=500, offset=0):
            if vehicle_id == mock_vehicle.id:
                return {"count": 1, "results": [_make_trip_payload("trip-v1-1", vehicle_id, 15.0)]}
            return {"count": 1, "results": [_make_trip_payload("trip-v2-1", vehicle_id, 20.0)]}

        mock_client.get_trips = AsyncMock(side_effect=get_trips)
        mock_client.get_trips_page = AsyncMock(side_effect=get_trips_page)

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            trip_coord = entry.runtime_data.trip_coordinator
            assert trip_coord.last_update_success is True
            assert "123" not in trip_coord.data
            assert trip_coord.data["456"].trip_count == 2

            entities = er.async_get(hass)
            unique_ids = {
                e.unique_id for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            assert f"{entry.entry_id}_vehicle_123_trip_count" not in unique_ids
            assert f"{entry.entry_id}_vehicle_456_trip_count" in unique_ids

            # Recovery registers vehicle 123 with its real trip data.
            v1_should_fail = False
            await trip_coord.async_refresh()
            await hass.async_block_till_done()

            assert trip_coord.data["123"].trip_count == 1
            assert trip_coord.data["123"].total_distance_km == 15.0
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            assert (
                hass.states.get(by_unique[f"{entry.entry_id}_vehicle_123_trip_count"]).state == "1"
            )
            assert (
                hass.states.get(
                    by_unique[f"{entry.entry_id}_vehicle_123_trip_distance_total"]
                ).state
                == "15.0"
            )

    async def test_trip_single_vehicle_first_failure_fails_update(
        self, hass, mock_client, mock_vehicle
    ):
        """A single vehicle failing on first refresh leaves trip coordinator failed without zeros."""
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        mock_client.get_trips = AsyncMock(side_effect=AutoPiTimeoutError("Timed out"))

        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            trip_coord = entry.runtime_data.trip_coordinator
            assert trip_coord.last_update_success is False
            assert trip_coord.data is None

    async def test_trip_preserves_genuine_zero_unsupported_404_and_vehicle_removal(
        self, hass, mock_client, mock_vehicle
    ):
        """Preserve genuine zero counts, 404 unsupported handling, and vehicle removal."""
        second_vehicle = replace(mock_vehicle, id=456, name="Second Vehicle", devices=["device2"])
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": mock_vehicle, "456": second_vehicle}

        mock_client.get_trips = AsyncMock(return_value=(0, []))
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            trip_coord = AutoPiTripCoordinator(hass, entry, base_coord)

            # Genuine zero count succeeds.
            await trip_coord.async_refresh()
            assert trip_coord.last_update_success is True
            assert trip_coord.data["123"].trip_count == 0
            assert trip_coord.data["123"].total_distance_km == 0.0

            # Vehicle removal prunes removed vehicle data and snapshots.
            base_coord.data = {"123": mock_vehicle}
            await trip_coord.async_refresh()
            assert "456" not in trip_coord.data
            assert "456" not in trip_coord._trip_totals_cache

            # 404 marks trips endpoint unsupported and stops further calls.
            mock_client.get_trips.side_effect = AutoPiAPIError("Not found", status_code=404)
            await trip_coord.async_refresh()
            assert trip_coord.last_update_success is True
            assert trip_coord.is_endpoint_supported(ENDPOINT_KEY_TRIPS) is False

            calls_after_404 = mock_client.get_trips.await_count
            await trip_coord.async_refresh()
            assert mock_client.get_trips.await_count == calls_after_404


class TestAutoPiPositionCoordinatorFailures:
    """Regression tests for position coordinator failure reporting."""

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_position_coordinator_fails_when_every_request_fails(
        self, hass, mock_client, mock_vehicle, error
    ):
        """When every request in a refresh fails transiently, report UpdateFailed."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": mock_vehicle}

        field = DataFieldValue(
            field_prefix="track.pos",
            field_name="alt",
            frequency=1.0,
            value_type="int",
            title="Altitude",
            last_seen=datetime.now(UTC),
            last_value=150,
            description="GPS altitude",
            last_update=datetime.now(UTC),
        )
        mock_client.get_most_recent_positions = AsyncMock(return_value=[])
        mock_client.get_data_fields = AsyncMock(return_value={"track.pos.alt": field})
        mock_client.get_recent_stats = AsyncMock(return_value=[])

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            pos_coord = AutoPiPositionCoordinator(hass, entry, base_coord)

            await pos_coord.async_refresh()
            assert pos_coord.last_update_success is True
            assert pos_coord.data["123"].data_fields is not None
            assert "track.pos.alt" in pos_coord.data["123"].data_fields

            mock_client.get_most_recent_positions.side_effect = error
            mock_client.get_data_fields.side_effect = error
            mock_client.get_recent_stats.side_effect = error

            await pos_coord.async_refresh()
            assert pos_coord.last_update_success is False
            # Previous data stays intact on UpdateFailed.
            assert pos_coord.data["123"].data_fields is not None
            assert "track.pos.alt" in pos_coord.data["123"].data_fields

    async def test_position_coordinator_partial_failure_keeps_other_vehicle_and_cached_fields(
        self, hass, mock_client, mock_vehicle
    ):
        """One failing vehicle does not fail the refresh or take other vehicles offline."""
        second_vehicle = replace(mock_vehicle, id=456, name="Second Vehicle", devices=["device2"])
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": mock_vehicle, "456": second_vehicle}

        now = datetime.now(UTC)
        alt_1 = DataFieldValue(
            field_prefix="track.pos",
            field_name="alt",
            frequency=1.0,
            value_type="int",
            title="Altitude",
            last_seen=now,
            last_value=150,
            description="GPS altitude",
            last_update=now,
        )
        alt_2 = replace(alt_1, last_value=275)

        fail_v1 = False

        async def get_data_fields(device_id, vehicle_id):
            if vehicle_id == 123:
                if fail_v1:
                    raise AutoPiTimeoutError("Timed out")
                return {"track.pos.alt": alt_1}
            return {"track.pos.alt": alt_2}

        async def get_recent_stats(device_id, from_timestamp, stat_type="event"):
            if device_id == "device1" and fail_v1:
                raise AutoPiTimeoutError("Timed out")
            return []

        mock_client.get_most_recent_positions = AsyncMock(return_value=[])
        mock_client.get_data_fields = AsyncMock(side_effect=get_data_fields)
        mock_client.get_recent_stats = AsyncMock(side_effect=get_recent_stats)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            pos_coord = AutoPiPositionCoordinator(hass, entry, base_coord)
            sensor_v1 = AutoPiDataFieldSensor(pos_coord, "123", "track.pos.alt", "GPS Altitude")

            await pos_coord.async_refresh()
            assert pos_coord.last_update_success is True
            assert sensor_v1.native_value == 150
            assert sensor_v1.available is True

            fail_v1 = True
            mock_client.get_most_recent_positions.side_effect = AutoPiConnectionError("Conn error")
            await pos_coord.async_refresh()

            assert pos_coord.last_update_success is True
            assert pos_coord.data["456"].data_fields is not None
            assert pos_coord.data["456"].data_fields["track.pos.alt"].last_value == 275
            # Data field sensor retains cached value on partial failure.
            assert sensor_v1.available is True
            assert sensor_v1.native_value == 150

    async def test_position_coordinator_404_endpoints_keep_handling(
        self, hass, mock_client, mock_vehicle
    ):
        """Unsupported 404 endpoints stay non-fatal unless all supported requests fail."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": replace(mock_vehicle, devices=[])}

        mock_client.get_most_recent_positions = AsyncMock(
            side_effect=AutoPiAPIError("Not found", status_code=404)
        )

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            pos_coord = AutoPiPositionCoordinator(hass, entry, base_coord)
            await pos_coord.async_refresh()

            assert pos_coord.last_update_success is True
            assert pos_coord.is_endpoint_supported(ENDPOINT_KEY_MOST_RECENT_POSITIONS) is False

            # With a device, 404 on recent_stats and 500 on data_fields means all supported requests failed.
            base_coord.data = {"123": mock_vehicle}
            mock_client.get_data_fields = AsyncMock(
                side_effect=AutoPiAPIError("Server error", status_code=500)
            )
            mock_client.get_recent_stats = AsyncMock(
                side_effect=AutoPiAPIError("Not found", status_code=404)
            )

            await pos_coord.async_refresh()
            assert pos_coord.last_update_success is False
            assert pos_coord.is_endpoint_supported(ENDPOINT_KEY_RECENT_STATS, "123") is False


class TestBaseCoordinatorAlertSummaryAndDiagnostics:
    """Regression tests for issue #767 alert summary removal and diagnostics gating."""

    async def test_base_update_does_not_request_fleet_alert_summary(
        self, hass, aioclient_mock, load_fixture
    ):
        """Base coordinator updates never send a request to the retired endpoint."""
        base_url = "https://autopi.example"
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key", "base_url": base_url})
        entry.add_to_hass(hass)
        aioclient_mock.get(
            f"{base_url}/vehicle/v2/profile", text=load_fixture("vehicle_profile_response.json")
        )
        for path, response in {
            "/logbook/fleet_summary/alerts/": {},
            "/logbook/fleet_summary/vehicles/": {},
            "/logbook/events/": {},
            "/rfid_events/": [],
            "/fleet/alerts/": {},
            "/logbook/charging_sessions/": [],
            "/obd/dtcs/": {},
            "/fleet/vehicles/123/geofence_summary/": {},
            "/fleet/vehicles/456/geofence_summary/": {},
            "/logbook/simplified_events/": {},
            "/logbook/events_histogram/": [],
            "/fleet/alerts/summary/": {},
        }.items():
            aioclient_mock.get(f"{base_url}{path}", json=response)

        coordinator = AutoPiDataUpdateCoordinator(hass, entry)
        await coordinator.async_refresh()

        assert coordinator.last_update_success is True
        assert coordinator.get_vehicle_count() == 2
        assert all(
            url.path != "/fleet/alerts/summary/" for _, url, _, _ in aioclient_mock.mock_calls
        )

    @pytest.mark.parametrize(
        ("dtcs", "expected_count"),
        [
            ([], 0),
            (
                [
                    DtcEntry(
                        code="P0300",
                        description="Random misfire",
                        occurred_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
                    )
                ],
                1,
            ),
        ],
        ids=["healthy-empty", "with-codes"],
    )
    async def test_base_update_skips_diagnostics_when_dtc_succeeds(
        self, hass, mock_client, mock_vehicle, dtcs, expected_count
    ):
        """Successful DTC reads skip diagnostics even when the DTC list is empty."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_obd_dtcs.return_value = dtcs
        mock_client.get_diagnostics.return_value = {"count": 4, "results": []}

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()

        assert coordinator.last_update_success is True
        assert mock_client.get_obd_dtcs.await_count == 1
        assert mock_client.get_diagnostics.await_count == 0
        assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) == expected_count

    async def test_base_update_falls_back_to_diagnostics_when_dtc_unsupported(
        self, hass, mock_client, mock_vehicle
    ):
        """When DTC endpoint returns 404, fall back to diagnostics for DTC count."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_obd_dtcs.side_effect = AutoPiAPIError("Not found", status_code=404)
        mock_client.get_diagnostics.return_value = {"count": 3, "results": []}

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()

            assert coordinator.last_update_success is True
            assert mock_client.get_obd_dtcs.await_count == 1
            assert mock_client.get_diagnostics.await_count == 1
            assert (
                coordinator.is_endpoint_supported(ENDPOINT_KEY_OBD_DTCS, str(mock_vehicle.id))
                is False
            )
            assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) == 3

            mock_client.get_diagnostics.return_value = {"count": 5, "results": []}
            await coordinator.async_refresh()

            assert mock_client.get_obd_dtcs.await_count == 1
            assert mock_client.get_diagnostics.await_count == 2
            assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) == 5

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_base_update_falls_back_to_diagnostics_when_dtc_fails_and_recovers(
        self, hass, mock_client, mock_vehicle, error
    ):
        """Transient DTC errors fall back to diagnostics, then recovery stops fetching diagnostics."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        mock_client.get_trips = AsyncMock(return_value=(0, []))
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
        mock_client.get_obd_dtcs.return_value = [
            DtcEntry(code="P0101", description="MAF range", occurred_at=None)
        ]
        mock_client.get_diagnostics.return_value = {"count": 4, "results": []}

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            entities = er.async_get(hass)
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            dtc_entity_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_dtc_count"]

            base_coord = entry.runtime_data.coordinator
            assert mock_client.get_diagnostics.await_count == 0
            assert hass.states.get(dtc_entity_id).state == "1"

            # Transient DTC failure falls back to diagnostics for the sensor state.
            mock_client.get_obd_dtcs.side_effect = error
            await base_coord.async_refresh()
            await hass.async_block_till_done()

            assert mock_client.get_diagnostics.await_count == 1
            assert hass.states.get(dtc_entity_id).state == "4"

            # Recovery with an empty DTC list reports 0 without polling diagnostics again.
            mock_client.get_obd_dtcs.side_effect = None
            mock_client.get_obd_dtcs.return_value = []
            await base_coord.async_refresh()
            await hass.async_block_till_done()

            assert mock_client.get_diagnostics.await_count == 1
            assert hass.states.get(dtc_entity_id).state == "0"

    async def test_base_update_falls_back_to_diagnostics_on_initial_dtc_failure(
        self, hass, mock_client, mock_vehicle
    ):
        """Initial DTC failure uses diagnostics fallback without fetching again once recovered."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_obd_dtcs.side_effect = AutoPiAPIError("Server error", status_code=500)
        mock_client.get_diagnostics.return_value = {"count": 2, "results": []}

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()

            assert coordinator.last_update_success is True
            assert mock_client.get_diagnostics.await_count == 1
            assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) == 2

            mock_client.get_obd_dtcs.side_effect = None
            mock_client.get_obd_dtcs.return_value = []
            await coordinator.async_refresh()

            assert mock_client.get_diagnostics.await_count == 1
            assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) == 0


class TestDtcInitialStateAndEvents:
    """Regression tests for issues #785 and #786 DTC initial state and events."""

    @pytest.mark.parametrize("error", _TRANSIENT_ERRORS)
    async def test_dtc_count_unknown_when_initial_dtc_and_diagnostics_fail(
        self, hass, mock_client, mock_vehicle, error
    ):
        """When both initial DTC and diagnostics reads fail, count stays None/unknown until established."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        mock_client.get_trips = AsyncMock(return_value=(0, []))
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
        mock_client.get_obd_dtcs.side_effect = error
        mock_client.get_diagnostics.side_effect = error

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            entities = er.async_get(hass)
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            dtc_entity_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_dtc_count"]

            base_coord = entry.runtime_data.coordinator
            assert base_coord.get_vehicle_dtc_count(str(mock_vehicle.id)) is None
            assert hass.states.get(dtc_entity_id).state == STATE_UNKNOWN

            # Once DTC endpoint succeeds with an empty list, count becomes 0.
            mock_client.get_obd_dtcs.side_effect = None
            mock_client.get_obd_dtcs.return_value = []
            await base_coord.async_refresh()
            await hass.async_block_till_done()

            assert base_coord.get_vehicle_dtc_count(str(mock_vehicle.id)) == 0
            assert hass.states.get(dtc_entity_id).state == "0"

    async def test_dtc_count_unknown_when_dtc_unsupported_or_no_device_and_diagnostics_unavailable(
        self, hass, mock_client, mock_vehicle
    ):
        """Return None when DTC is 404 and diagnostics fails, or DTC fails with no device."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_obd_dtcs.side_effect = AutoPiAPIError("Not found", status_code=404)
        mock_client.get_diagnostics.side_effect = AutoPiAPIError("Server error", status_code=500)

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()
            assert coordinator.get_vehicle_dtc_count(str(mock_vehicle.id)) is None

        # Also verify non-404 DTC failure when vehicle has no primary device for fallback.
        no_device_vehicle = replace(mock_vehicle, id=456, devices=[])
        mock_client.get_vehicles.return_value = [no_device_vehicle]
        mock_client.get_obd_dtcs.side_effect = AutoPiAPIError("Server error", status_code=500)

        with patch_autopi_dependencies(mock_client):
            coordinator = AutoPiDataUpdateCoordinator(hass, entry)
            await coordinator.async_refresh()
            assert coordinator.get_vehicle_dtc_count(str(no_device_vehicle.id)) is None

    async def test_first_dtc_after_empty_initial_response_fires_event(
        self, hass, mock_client, mock_vehicle
    ):
        """An initial empty DTC poll marks initialization complete so the first subsequent DTC fires."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        mock_client.get_trips = AsyncMock(return_value=(0, []))
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
        mock_client.get_obd_dtcs.return_value = []

        fired_events = []
        hass.bus.async_listen(f"{DOMAIN}_dtc_event", fired_events.append)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            entities = er.async_get(hass)
            by_unique = {
                e.unique_id: e.entity_id
                for e in er.async_entries_for_config_entry(entities, entry.entry_id)
            }
            dtc_entity_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_dtc_count"]
            dtc_event_entity_id = by_unique[f"{entry.entry_id}_vehicle_{mock_vehicle.id}_dtc_event"]

            assert hass.states.get(dtc_entity_id).state == "0"
            assert hass.states.get(dtc_event_entity_id).state == STATE_UNKNOWN
            assert fired_events == []

            # First DTC appears on a later poll: must fire an event.
            occurred_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
            mock_client.get_obd_dtcs.return_value = [
                DtcEntry(code="P0300", description="Random misfire", occurred_at=occurred_at)
            ]
            base_coord = entry.runtime_data.coordinator
            await base_coord.async_refresh()
            await hass.async_block_till_done()

            assert len(fired_events) == 1
            assert fired_events[0].data == {
                "vehicle_id": str(mock_vehicle.id),
                "dtc_code": "P0300",
                "description": "Random misfire",
                "occurred_at": occurred_at.isoformat(),
            }
            assert hass.states.get(dtc_entity_id).state == "1"
            event_state = hass.states.get(dtc_event_entity_id)
            assert event_state.attributes["event_type"] == "dtc"
            assert event_state.attributes["dtc_code"] == "P0300"

            # Same DTC on subsequent poll must not re-fire.
            await base_coord.async_refresh()
            await hass.async_block_till_done()
            assert len(fired_events) == 1

            # Clearing DTCs and re-occurring later must fire again.
            mock_client.get_obd_dtcs.return_value = []
            await base_coord.async_refresh()
            await hass.async_block_till_done()
            assert hass.states.get(dtc_entity_id).state == "0"
            assert len(fired_events) == 1

            mock_client.get_obd_dtcs.return_value = [
                DtcEntry(code="P0300", description="Random misfire", occurred_at=occurred_at)
            ]
            await base_coord.async_refresh()
            await hass.async_block_till_done()
            assert len(fired_events) == 2

    async def test_initial_dtc_present_on_startup_does_not_fire_event(
        self, hass, mock_client, mock_vehicle
    ):
        """Existing DTCs on startup suppress the initial event and only fire on newer codes."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)
        occurred_1 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
        occurred_2 = datetime(2026, 1, 1, 11, 0, tzinfo=UTC)
        initial_dtc = DtcEntry(code="P0101", description="MAF range", occurred_at=occurred_1)
        mock_client.get_vehicles.return_value = [mock_vehicle]
        mock_client.get_data_fields.return_value = {}
        mock_client.get_trips = AsyncMock(return_value=(0, []))
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
        mock_client.get_obd_dtcs.return_value = [initial_dtc]

        fired_events = []
        hass.bus.async_listen(f"{DOMAIN}_dtc_event", fired_events.append)

        with (
            patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_client),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
        ):
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            assert fired_events == []

            base_coord = entry.runtime_data.coordinator
            await base_coord.async_refresh()
            await hass.async_block_till_done()
            assert fired_events == []

            mock_client.get_obd_dtcs.return_value = [
                initial_dtc,
                DtcEntry(
                    code="P0420",
                    description="Catalyst efficiency",
                    occurred_at=occurred_2,
                ),
            ]
            await base_coord.async_refresh()
            await hass.async_block_till_done()

            assert len(fired_events) == 1
            assert fired_events[0].data["dtc_code"] == "P0420"


class TestSecondaryCoordinatorReauth:
    """Regression tests for propagating reauthentication from secondary coordinators."""

    @pytest.mark.parametrize(
        "failing_method",
        [
            "get_most_recent_positions",
            "get_data_fields",
            "get_recent_stats",
        ],
    )
    async def test_position_coordinator_auth_error_raises_config_entry_auth_failed(
        self, hass, mock_client, mock_vehicle, failing_method
    ):
        """Position coordinator raises ConfigEntryAuthFailed on authentication errors."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": mock_vehicle}

        mock_client.get_most_recent_positions = AsyncMock(return_value=[])
        mock_client.get_data_fields = AsyncMock(return_value={})
        mock_client.get_recent_stats = AsyncMock(return_value=[])
        getattr(mock_client, failing_method).side_effect = AutoPiAuthenticationError(
            "Invalid API key"
        )

        with patch_autopi_dependencies(mock_client):
            pos_coord = AutoPiPositionCoordinator(hass, entry, base_coord)

            with pytest.raises(ConfigEntryAuthFailed, match="Authentication failed"):
                await pos_coord._async_update_data()

    @pytest.mark.parametrize("failing_method", ["get_trips", "get_trips_page"])
    async def test_trip_coordinator_auth_error_raises_config_entry_auth_failed(
        self, hass, mock_client, mock_vehicle, failing_method
    ):
        """Trip coordinator raises ConfigEntryAuthFailed on authentication errors."""
        entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
        entry.add_to_hass(hass)

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {"123": mock_vehicle}

        mock_client.get_trips = AsyncMock(
            return_value=(1, [_make_trip("trip-1", mock_vehicle.id, 10.0)])
        )
        mock_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
        getattr(mock_client, failing_method).side_effect = AutoPiAuthenticationError(
            "Invalid API key"
        )

        with patch_autopi_dependencies(mock_client):
            trip_coord = AutoPiTripCoordinator(hass, entry, base_coord)

            with pytest.raises(ConfigEntryAuthFailed, match="Authentication failed"):
                await trip_coord._async_update_data()

    @pytest.mark.parametrize("coordinator_kind", ["position", "trip"])
    async def test_secondary_coordinator_auth_failure_stops_polling_and_starts_reauth(
        self, hass, mock_client, mock_vehicle, coordinator_kind
    ):
        """Secondary coordinators hand auth failures to Home Assistant to start reauth."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={"api_key": "test_key", "selected_vehicles": [str(mock_vehicle.id)]},
        )
        entry.add_to_hass(hass)
        # Load the integration's config flow before the coordinator refresh.
        await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        for flow in list(hass.config_entries.flow.async_progress_by_handler(DOMAIN)):
            hass.config_entries.flow.async_abort(flow["flow_id"])

        base_coord = AutoPiDataUpdateCoordinator(hass, entry)
        base_coord.data = {str(mock_vehicle.id): mock_vehicle}

        if coordinator_kind == "position":
            mock_client.get_most_recent_positions = AsyncMock(return_value=[])
            failing_mock = AsyncMock(side_effect=AutoPiAuthenticationError("Invalid API key"))
            mock_client.get_data_fields = failing_mock
            coordinator: AutoPiPositionCoordinator | AutoPiTripCoordinator = (
                AutoPiPositionCoordinator(hass, entry, base_coord)
            )
        else:
            failing_mock = AsyncMock(side_effect=AutoPiAuthenticationError("Invalid API key"))
            mock_client.get_trips = failing_mock
            coordinator = AutoPiTripCoordinator(hass, entry, base_coord)

        with patch_autopi_dependencies(mock_client):
            remove_listener = coordinator.async_add_listener(Mock())
            try:
                await coordinator.async_refresh()
                await hass.async_block_till_done()

                assert not coordinator.last_update_success
                assert isinstance(coordinator.last_exception, ConfigEntryAuthFailed)
                flows = list(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))
                assert len(flows) == 1
                assert flows[0]["step_id"] == "reauth_confirm"

                async_fire_time_changed(
                    hass,
                    datetime.now(UTC) + coordinator.update_interval * 2,  # ty: ignore[unsupported-operator]
                )
                await hass.async_block_till_done()
                assert failing_mock.await_count == 1
                assert list(entry.async_get_active_flows(hass, {SOURCE_REAUTH})) == flows
            finally:
                remove_listener()
                await coordinator.async_shutdown()
