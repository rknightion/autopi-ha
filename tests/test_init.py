"""Test the AutoPi integration init."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.autopi.const import CONF_DISCOVERY_ENABLED, CONF_UPDATE_INTERVAL_FAST, DOMAIN
from custom_components.autopi.types import AutoPiVehicle, DataFieldValue


async def test_setup_entry(hass: HomeAssistant) -> None:
    """Test setting up the integration."""
    # Create a mock config entry
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry_id"
    mock_entry.domain = DOMAIN
    mock_entry.title = "AutoPi"
    mock_entry.data = {
        "api_key": "test_api_key",
        "base_url": "https://api.autopi.io",
        "selected_vehicles": ["123"],
        "scan_interval": 5,
    }
    mock_entry.options = {}
    mock_entry.add_update_listener = MagicMock(return_value=lambda: None)
    mock_entry.async_on_unload = MagicMock()

    # Mock the coordinator and its methods
    with (
        patch("custom_components.autopi.AutoPiDataUpdateCoordinator") as mock_coordinator_class,
        patch(
            "custom_components.autopi.AutoPiPositionCoordinator"
        ) as mock_position_coordinator_class,
        patch("custom_components.autopi.AutoPiTripCoordinator") as mock_trip_coordinator_class,
        patch("custom_components.autopi.get_auto_zero_manager") as mock_auto_zero_manager,
    ):
        mock_coordinator = AsyncMock()
        mock_coordinator.async_config_entry_first_refresh = AsyncMock()
        mock_coordinator.get_vehicle_count = MagicMock(return_value=1)
        mock_coordinator.data = {}  # Add empty data to prevent the RuntimeWarning
        mock_coordinator.get_unsupported_endpoints = MagicMock(return_value=(set(), {}))
        mock_coordinator_class.return_value = mock_coordinator

        mock_position_coordinator = AsyncMock()
        mock_position_coordinator.async_config_entry_first_refresh = AsyncMock()
        mock_position_coordinator.get_unsupported_endpoints = MagicMock(return_value=(set(), {}))
        mock_position_coordinator_class.return_value = mock_position_coordinator

        mock_trip_coordinator = AsyncMock()
        mock_trip_coordinator.async_config_entry_first_refresh = AsyncMock()
        mock_trip_coordinator.get_unsupported_endpoints = MagicMock(return_value=(set(), {}))
        mock_trip_coordinator_class.return_value = mock_trip_coordinator

        mock_auto_zero = AsyncMock()
        mock_auto_zero.async_initialize = AsyncMock()
        mock_auto_zero_manager.return_value = mock_auto_zero

        # Mock platform setup
        with patch(
            "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
            return_value=None,
        ):
            # Test the setup
            from custom_components.autopi import async_setup_entry

            result = await async_setup_entry(hass, mock_entry)
            assert result is True

            # Verify the coordinators were created and stored on the entry.
            assert mock_entry.runtime_data.coordinator is mock_coordinator
            assert mock_entry.runtime_data.position_coordinator is mock_position_coordinator
            assert mock_entry.runtime_data.trip_coordinator is mock_trip_coordinator


@pytest.fixture
def vehicle_client(mock_autopi_client: Mock, mock_vehicle: AutoPiVehicle) -> Iterator[Mock]:
    """Serve one vehicle to the real integration without making network requests."""
    mock_autopi_client.get_vehicles.return_value = [mock_vehicle]
    mock_autopi_client.get_trips.return_value = (0, [])
    mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        yield mock_autopi_client


def _entry_entities(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, er.RegistryEntry]:
    return {
        entity.unique_id: entity
        for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


async def test_optional_coordinators_recover_without_reload(
    hass: HomeAssistant,
    vehicle_client: Mock,
    mock_vehicle: AutoPiVehicle,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Start with core entities and add optional entities once when data arrives."""
    vehicle_client.get_most_recent_positions.side_effect = RuntimeError("position fetch failed")
    vehicle_client.get_trips.side_effect = RuntimeError("trip fetch failed")
    entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test_key"})
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id), (
        "Optional fetch failures must not block entry setup"
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    prefix = f"{entry.entry_id}_vehicle_{mock_vehicle.id}_"
    position_suffixes = {
        "tracker",
        "movement",
        "tracker_online",
        "last_communication",
        "data_field_track_pos_nsat",
        "data_field_obd_rpm_value",
        "data_field_obd_bat_state_binary",
        "data_field_std_ignition_value_binary",
    }
    trip_suffixes = {
        "trip_count",
        "last_trip_distance",
        "trip_distance_total",
        "trip_speed_average",
    }
    before = _entry_entities(hass, entry)
    core = before[f"{prefix}vehicle"]
    assert hass.states.get(core.entity_id).state == mock_vehicle.license_plate
    assert all(f"{prefix}{suffix}" not in before for suffix in position_suffixes | trip_suffixes)

    vehicle_client.get_most_recent_positions.side_effect = None
    vehicle_client.get_trips.side_effect = None
    now = datetime.now(UTC)
    vehicle_client.get_data_fields.return_value = {
        field_id: DataFieldValue(
            field_prefix=field_id.rsplit(".", 1)[0],
            field_name=field_id.rsplit(".", 1)[1],
            frequency=1,
            value_type="int",
            title="Test field",
            last_seen=now,
            last_value=value,
            description="",
            last_update=now,
        )
        for field_id, value in {
            "track.pos.nsat": 6,
            "obd.rpm.value": 2000,
            "obd.bat.state": 1,
            "std.ignition.value": 1,
        }.items()
    }
    position = entry.runtime_data.position_coordinator
    trip = entry.runtime_data.trip_coordinator
    await position.async_refresh()
    await trip.async_refresh()
    await hass.async_block_till_done()

    recovered = _entry_entities(hass, entry)
    assert all(f"{prefix}{suffix}" in recovered for suffix in position_suffixes)
    assert all(f"{prefix}{suffix}" not in recovered for suffix in trip_suffixes)

    # A successful poll with no trips is not the last chance to add trip entities.
    vehicle_client.get_trips.return_value = (1, [])
    await trip.async_refresh()
    await hass.async_block_till_done()
    with_trips = _entry_entities(hass, entry)
    assert all(f"{prefix}{suffix}" in with_trips for suffix in trip_suffixes)
    assert hass.states.get(with_trips[f"{prefix}trip_count"].entity_id).state == "1"
    assert core.device_id is not None
    assert all(
        with_trips[f"{prefix}{suffix}"].device_id == core.device_id
        for suffix in position_suffixes | trip_suffixes
    )
    assert all(with_trips[key].entity_id == entity.entity_id for key, entity in before.items())

    await position.async_refresh()
    await trip.async_refresh()
    await hass.async_block_till_done()
    assert _entry_entities(hass, entry) == with_trips
    assert "Platform autopi does not generate unique IDs" not in caplog.text


@pytest.mark.parametrize("optional_failure", [False, True], ids=["healthy", "recovering"])
async def test_single_startup_poll_and_regular_refreshes(
    hass: HomeAssistant, vehicle_client: Mock, optional_failure: bool
) -> None:
    """Poll once at setup, then keep all three coordinators on their normal interval."""
    interval_minutes = 3
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "test_key"},
        options={CONF_UPDATE_INTERVAL_FAST: interval_minutes},
    )
    if optional_failure:
        vehicle_client.get_most_recent_positions.side_effect = RuntimeError("position fetch failed")
        vehicle_client.get_trips.side_effect = RuntimeError("trip fetch failed")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert vehicle_client.get_vehicles.await_count == 1, "Setup must fetch vehicles once"
    vehicle_client.get_most_recent_positions.assert_awaited_once()
    vehicle_client.get_trips.assert_awaited_once()

    vehicle_client.get_most_recent_positions.side_effect = None
    vehicle_client.get_trips.side_effect = None
    async_fire_time_changed(hass, datetime.now(UTC) + timedelta(minutes=interval_minutes))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert vehicle_client.get_vehicles.await_count == 2
    assert vehicle_client.get_most_recent_positions.await_count == 2
    assert vehicle_client.get_trips.await_count == 2


@pytest.mark.parametrize("interval_changed", [False, True], ids=["refresh", "reload"])
async def test_options_update_refreshes_or_reloads(
    hass: HomeAssistant, vehicle_client: Mock, interval_changed: bool
) -> None:
    """Refresh every coordinator, reloading only when the polling interval changes."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "test_key"},
        options={CONF_UPDATE_INTERVAL_FAST: 3},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime_data = entry.runtime_data

    interval = 5 if interval_changed else 3
    hass.config_entries.async_update_entry(
        entry,
        options={CONF_UPDATE_INTERVAL_FAST: interval, CONF_DISCOVERY_ENABLED: False},
    )
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert (entry.runtime_data is not runtime_data) == interval_changed
    assert vehicle_client.get_vehicles.await_count == 2
    assert vehicle_client.get_most_recent_positions.await_count == 2
    assert vehicle_client.get_trips.await_count == 2
