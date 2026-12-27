"""Which vehicles an entry covers, and what the logs say about them."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.const import CONF_DISCOVERY_ENABLED, CONF_SELECTED_VEHICLES, DOMAIN
from custom_components.autopi.exceptions import AutoPiConnectionError
from custom_components.autopi.types import AutoPiVehicle

FIRST = "987654321"
SECOND = "987654322"
DEVICES = ("987000111", "987000222")


def _vehicle(vehicle_id: str, device_id: str) -> AutoPiVehicle:
    return AutoPiVehicle(
        id=int(vehicle_id),
        name=f"Vehicle {device_id[-3:]}",
        license_plate="",
        vin="",
        year=2020,
        type="ICE",
        battery_voltage=12,
        devices=[device_id],
        make_id=1,
        model_id=1,
    )


@pytest.fixture
def client(mock_autopi_client):
    """Serve a two vehicle account to every coordinator."""
    mock_autopi_client.get_vehicles.return_value = [
        _vehicle(FIRST, DEVICES[0]),
        _vehicle(SECOND, DEVICES[1]),
    ]
    mock_autopi_client.get_trips.return_value = (0, [])
    mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
    mock_autopi_client.get_device_events.return_value = []
    mock_autopi_client.get_rfid_events.return_value = []
    mock_autopi_client.get_recent_stats.return_value = []
    mock_autopi_client.get_most_recent_positions.return_value = []
    with (
        patch(
            "custom_components.autopi.coordinator.AutoPiClient",
            return_value=mock_autopi_client,
        ),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        yield mock_autopi_client


async def _set_up(hass: HomeAssistant, selected: list[str], minor_version: int) -> MockConfigEntry:
    """Set up an entry stored the way an earlier release wrote it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=minor_version,
        data={"api_key": "test_api_key", CONF_SELECTED_VEHICLES: selected},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _covered(entry: MockConfigEntry) -> set[str]:
    return set(entry.runtime_data.coordinator.data)


@pytest.mark.parametrize("minor_version", [0, 1])
@pytest.mark.parametrize(
    ("selected", "covered"),
    [([], {FIRST, SECOND}), ([SECOND], {SECOND})],
)
async def test_upgrade_keeps_what_an_entry_covers(
    hass: HomeAssistant,
    client: Mock,
    selected: list[str],
    covered: set[str],
    minor_version: int,
) -> None:
    """An existing entry covers the same vehicles after the upgrade."""
    entry = await _set_up(hass, selected, minor_version)
    assert _covered(entry) == covered

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _covered(entry) == covered


async def _confirm_vehicle_absence(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Refresh three consecutive times to confirm a missing vehicle's removal."""
    for _ in range(3):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()


async def test_removing_the_last_selected_vehicle_covers_none(
    hass: HomeAssistant, client: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Losing the only selected vehicle never widens the entry."""
    entry = await _set_up(hass, [FIRST], 0)
    assert _covered(entry) == {FIRST}

    client.get_vehicles.return_value = [_vehicle(SECOND, DEVICES[1])]
    await _confirm_vehicle_absence(hass, entry)
    assert _covered(entry) == set()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _covered(entry) == set()

    # The other vehicle is still only offered, and confirming it adds just that one.
    client.get_vehicles.return_value = [
        _vehicle(FIRST, DEVICES[0]),
        _vehicle(SECOND, DEVICES[1]),
    ]
    [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    assert _covered(entry) == {SECOND}


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_returning_vehicle_restores_entities_once(
    hass: HomeAssistant, client: Mock, scoped: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Restore all-vehicle entities automatically, or after scoped selection is confirmed."""
    data: dict[str, str | list[str]] = {"api_key": "test_key"}
    if scoped:
        data[CONF_SELECTED_VEHICLES] = [FIRST, SECOND]
    entry = MockConfigEntry(
        domain=DOMAIN, data=data, minor_version=2, options={CONF_DISCOVERY_ENABLED: scoped}
    )
    entry.add_to_hass(hass)
    vehicles = client.get_vehicles.return_value
    client.get_trips.return_value = (1, [])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    identifier = (DOMAIN, f"vehicle_{FIRST}")
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"

    def entity_ids() -> dict[str, str]:
        return {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        }

    before = entity_ids()
    assert {
        f"{prefix}{suffix}" for suffix in ("vehicle", "events", "tracker", "movement", "trip_count")
    } <= before.keys()
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None

    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    without_first = {key: value for key, value in before.items() if not key.startswith(prefix)}
    assert entity_ids() == without_first
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is None

    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    if scoped:
        assert entry.data[CONF_SELECTED_VEHICLES] == [SECOND]
        assert entity_ids() == without_first
        [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done()
        assert entry.data[CONF_SELECTED_VEHICLES] == [SECOND, FIRST]
    else:
        assert CONF_SELECTED_VEHICLES not in entry.data
        assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    assert entity_ids() == before, "Returning vehicle entities were not restored"
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None
    assert hass.states.get(before[f"{prefix}trip_count"]).state == "1"

    for coordinator in entry.runtime_data.coordinators.values():
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert entity_ids() == before
    assert "does not generate unique IDs" not in caplog.text


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_returning_vehicle_after_entry_reload(
    hass: HomeAssistant, client: Mock, scoped: bool
) -> None:
    """Reloading while a vehicle is absent does not change how it can return."""
    entry = await _set_up(hass, [FIRST, SECOND] if scoped else [], 1)
    vehicles = client.get_vehicles.return_value
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"

    def vehicle_entities() -> dict[str, str]:
        return {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.unique_id.startswith(prefix)
        }

    before = vehicle_entities()
    assert f"{prefix}vehicle" in before
    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    assert not vehicle_entities()

    saved_data = dict(entry.data)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not vehicle_entities()
    assert dict(entry.data) == saved_data

    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    if scoped:
        assert not vehicle_entities()
        assert entry.data[CONF_SELECTED_VEHICLES] == [SECOND]
        [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done()
        assert entry.data[CONF_SELECTED_VEHICLES] == [SECOND, FIRST]
    else:
        assert vehicle_entities() == before, "Returning vehicle stayed missing after entry reload"
        assert dict(entry.data) == saved_data
        assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    assert vehicle_entities() == before


async def test_returning_vehicle_after_ha_restart(
    hass: HomeAssistant, client: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    """An all-vehicles entry still restores a returning vehicle after HA restarts."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "test_api_key"},
        minor_version=2,
        options={CONF_DISCOVERY_ENABLED: False},
    )
    entry.add_to_hass(hass)
    vehicles = client.get_vehicles.return_value
    client.get_trips.return_value = (1, [])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    identifier = (DOMAIN, f"vehicle_{FIRST}")
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"

    def vehicle_entities() -> dict[str, str]:
        return {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.unique_id.startswith(prefix)
        }

    before = vehicle_entities()
    assert {
        f"{prefix}{suffix}" for suffix in ("vehicle", "events", "tracker", "movement", "trip_count")
    } <= before.keys()
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None

    # Vehicle disappears from the API response.
    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    assert not vehicle_entities()
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is None

    # Simulate a Home Assistant restart while the vehicle is still absent.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for key in [k for k in hass.data if isinstance(k, str) and k.startswith(DOMAIN)]:
        hass.data.pop(key)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not vehicle_entities()
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is None

    # Vehicle returns in the API response with discovery disabled.
    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert vehicle_entities() == before, (
        "Returning vehicle entities were not restored after HA restart"
    )
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None
    assert hass.states.get(before[f"{prefix}trip_count"]).state == "1"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    # Subsequent refreshes keep entities intact without triggering reload loops.
    runtime_data = entry.runtime_data
    for coordinator in entry.runtime_data.coordinators.values():
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert entry.runtime_data is runtime_data
    assert vehicle_entities() == before
    assert "does not generate unique IDs" not in caplog.text


async def test_returning_vehicle_after_ha_restart_with_discovery_enabled(
    hass: HomeAssistant, client: Mock, hass_storage: dict[str, object]
) -> None:
    """With discovery enabled, a returning vehicle restores automatically after HA restarts."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "test_api_key"},
        minor_version=2,
        options={CONF_DISCOVERY_ENABLED: True},
    )
    entry.add_to_hass(hass)
    vehicles = client.get_vehicles.return_value
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"

    def vehicle_entities() -> dict[str, str]:
        return {
            entity.unique_id: entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.unique_id.startswith(prefix)
        }

    before = vehicle_entities()
    assert f"{prefix}vehicle" in before

    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    assert not vehicle_entities()
    assert "autopi.removed_vehicles" in hass_storage

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for key in [k for k in hass.data if isinstance(k, str) and k.startswith(DOMAIN)]:
        hass.data.pop(key)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not vehicle_entities()

    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert vehicle_entities() == before
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert "autopi.removed_vehicles" not in hass_storage


async def test_removed_vehicle_present_at_restart_and_entry_removal_clears_store(
    hass: HomeAssistant, client: Mock, hass_storage: dict[str, object]
) -> None:
    """Startup clears already-returned vehicles from storage; entry removal cleans up too."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "test_api_key"},
        minor_version=2,
        options={CONF_DISCOVERY_ENABLED: False},
    )
    entry.add_to_hass(hass)
    vehicles = client.get_vehicles.return_value
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    assert "autopi.removed_vehicles" in hass_storage

    # Restart while the vehicle is already present again.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for key in [k for k in hass.data if isinstance(k, str) and k.startswith(DOMAIN)]:
        hass.data.pop(key)

    client.get_vehicles.return_value = vehicles
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert "autopi.removed_vehicles" not in hass_storage

    # Remove again, then delete the config entry: stored state is cleaned up.
    client.get_vehicles.return_value = [vehicles[1]]
    await _confirm_vehicle_absence(hass, entry)
    assert "autopi.removed_vehicles" in hass_storage

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "autopi.removed_vehicles" not in hass_storage


def _assert_no_ids_above_debug(caplog: pytest.LogCaptureFixture) -> None:
    """Check our log lines, leaving out the documented startup summary."""
    summary = ("AutoPi startup:", "AutoPi discovery:", "AutoPi optional endpoints")
    for record in caplog.records:
        message = record.getMessage()
        if (
            record.levelno <= logging.DEBUG
            or not record.name.startswith("custom_components.autopi")
            or message.startswith(summary)
        ):
            continue
        for identifier in (FIRST, SECOND, *DEVICES):
            assert identifier not in message


async def test_removal_and_fetch_failures_log_no_ids(
    hass: HomeAssistant, client: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Warnings from the coordinators name no vehicle or device id."""
    client.get_device_events.side_effect = AutoPiConnectionError("offline")
    client.get_data_fields.side_effect = AutoPiConnectionError("offline")
    client.get_recent_stats.side_effect = AutoPiConnectionError("offline")
    client.get_vehicle_alerts.side_effect = AutoPiConnectionError("offline")
    # A vehicle with no name or plate in AutoPi is named after its id.
    unnamed = _vehicle(SECOND, DEVICES[1])
    unnamed.name = f"Vehicle {SECOND}"
    client.get_vehicles.return_value = [_vehicle(FIRST, DEVICES[0]), unnamed]
    entry = await _set_up(hass, [FIRST, SECOND], 0)

    client.get_vehicles.return_value = [unnamed]
    await _confirm_vehicle_absence(hass, entry)

    for expected in (
        "Failed to fetch events",
        "Failed to fetch data fields",
        "Failed to fetch recent stats",
        "Failed to fetch alerts",
        "no longer exist",
    ):
        assert expected in caplog.text
    _assert_no_ids_above_debug(caplog)


async def _set_up_entry(
    hass: HomeAssistant,
    *,
    scoped: bool,
    discovery_enabled: bool = True,
) -> MockConfigEntry:
    """Set up a current-version entry covering either selected or all vehicles."""
    data: dict[str, str | list[str]] = {"api_key": "test_key"}
    if scoped:
        data[CONF_SELECTED_VEHICLES] = [FIRST, SECOND]
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=data,
        minor_version=2,
        options={CONF_DISCOVERY_ENABLED: discovery_enabled},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entry_entity_ids(hass: HomeAssistant, entry_id: str) -> dict[str, str]:
    """Return unique_id -> entity_id mapping for a config entry."""
    registry = er.async_get(hass)
    return {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, entry_id)
    }


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_vehicle_missing_once_then_returning_keeps_device_and_entities(
    hass: HomeAssistant, client: Mock, scoped: bool
) -> None:
    """A single refresh omitting a vehicle keeps its device, entities, and selection."""
    vehicles = client.get_vehicles.return_value
    entry = await _set_up_entry(hass, scoped=scoped)

    devices = dr.async_get(hass)
    identifier = (DOMAIN, f"vehicle_{FIRST}")
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"
    before = _entry_entity_ids(hass, entry.entry_id)
    assert f"{prefix}vehicle" in before
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None

    # Missing once must not delete device, entities, or saved selection.
    client.get_vehicles.return_value = [vehicles[1]]
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None
    assert _entry_entity_ids(hass, entry.entry_id) == before
    if scoped:
        assert set(entry.data[CONF_SELECTED_VEHICLES]) == {FIRST, SECOND}
    else:
        assert CONF_SELECTED_VEHICLES not in entry.data

    # Returning on the next refresh restores availability without discovery.
    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None
    assert _entry_entity_ids(hass, entry.entry_id) == before
    assert _covered(entry) == {FIRST, SECOND}
    vehicle_state = hass.states.get(before[f"{prefix}vehicle"])
    assert vehicle_state is not None
    assert vehicle_state.state != "unavailable"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    if scoped:
        assert set(entry.data[CONF_SELECTED_VEHICLES]) == {FIRST, SECOND}


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_empty_vehicle_list_ignores_removal(
    hass: HomeAssistant, client: Mock, scoped: bool
) -> None:
    """Empty vehicle lists never remove devices, entities, or saved selections."""
    vehicles = client.get_vehicles.return_value
    entry = await _set_up_entry(hass, scoped=scoped)

    devices = dr.async_get(hass)
    first_id = (DOMAIN, f"vehicle_{FIRST}")
    second_id = (DOMAIN, f"vehicle_{SECOND}")
    before = _entry_entity_ids(hass, entry.entry_id)

    client.get_vehicles.return_value = []
    for _ in range(4):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is not None
    assert devices.async_get_device_by_identifier(second_id, entry.entry_id) is not None
    assert _entry_entity_ids(hass, entry.entry_id) == before
    if scoped:
        assert set(entry.data[CONF_SELECTED_VEHICLES]) == {FIRST, SECOND}
    else:
        assert CONF_SELECTED_VEHICLES not in entry.data

    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _covered(entry) == {FIRST, SECOND}
    assert _entry_entity_ids(hass, entry.entry_id) == before
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_vehicle_removed_only_after_consecutive_missing_refreshes(
    hass: HomeAssistant, client: Mock, scoped: bool
) -> None:
    """Confirm removal only after three consecutive non-empty absences."""
    vehicles = client.get_vehicles.return_value
    entry = await _set_up_entry(hass, scoped=scoped)

    devices = dr.async_get(hass)
    first_id = (DOMAIN, f"vehicle_{FIRST}")
    second_id = (DOMAIN, f"vehicle_{SECOND}")
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"
    before = _entry_entity_ids(hass, entry.entry_id)
    without_first = {key: value for key, value in before.items() if not key.startswith(prefix)}

    # Missing twice is not yet confirmed.
    client.get_vehicles.return_value = [vehicles[1]]
    for _ in range(2):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()
        assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is not None
        assert _entry_entity_ids(hass, entry.entry_id) == before

    # Returning resets the absence counter.
    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _covered(entry) == {FIRST, SECOND}
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    # Missing twice again after reset still keeps the vehicle.
    client.get_vehicles.return_value = [vehicles[1]]
    for _ in range(2):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()
        assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is not None
        assert _entry_entity_ids(hass, entry.entry_id) == before

    # An empty list does not count toward confirmation or trigger removal.
    client.get_vehicles.return_value = []
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is not None
    assert _entry_entity_ids(hass, entry.entry_id) == before

    # Third non-empty refresh omitting the vehicle confirms removal.
    client.get_vehicles.return_value = [vehicles[1]]
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is None
    assert devices.async_get_device_by_identifier(second_id, entry.entry_id) is not None
    assert _entry_entity_ids(hass, entry.entry_id) == without_first
    if scoped:
        assert entry.data[CONF_SELECTED_VEHICLES] == [SECOND]
    else:
        assert CONF_SELECTED_VEHICLES not in entry.data


@pytest.mark.parametrize(
    "initial_response",
    [[1], []],
    ids=["omitted_one", "empty_initial"],
)
async def test_selected_vehicle_missing_during_initial_refresh_restores_on_return(
    hass: HomeAssistant, client: Mock, initial_response: list[int]
) -> None:
    """Restore entities for a selected vehicle absent at setup, without spurious reloads."""
    vehicles = client.get_vehicles.return_value
    client.get_vehicles.return_value = [vehicles[index] for index in initial_response]
    client.get_trips.return_value = (1, [])

    entry = await _set_up_entry(hass, scoped=True)
    devices = dr.async_get(hass)
    first_id = (DOMAIN, f"vehicle_{FIRST}")
    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"

    assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is None
    assert f"{prefix}vehicle" not in _entry_entity_ids(hass, entry.entry_id)
    assert set(entry.data[CONF_SELECTED_VEHICLES]) == {FIRST, SECOND}

    # Returning on refresh 2 before confirmation restores its device and entities.
    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert devices.async_get_device_by_identifier(first_id, entry.entry_id) is not None
    restored = _entry_entity_ids(hass, entry.entry_id)
    assert {
        f"{prefix}{suffix}" for suffix in ("vehicle", "events", "tracker", "movement", "trip_count")
    } <= restored.keys()
    vehicle_state = hass.states.get(restored[f"{prefix}vehicle"])
    assert vehicle_state is not None
    assert vehicle_state.state != "unavailable"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert set(entry.data[CONF_SELECTED_VEHICLES]) == {FIRST, SECOND}

    # A vehicle already present at setup that misses one refresh and returns must not reload.
    loaded_coordinator = entry.runtime_data.coordinator
    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        client.get_vehicles.return_value = [vehicles[1]]
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

        client.get_vehicles.return_value = vehicles
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    schedule_reload.assert_not_called()
    assert entry.runtime_data.coordinator is loaded_coordinator
    assert _entry_entity_ids(hass, entry.entry_id) == restored
    vehicle_state = hass.states.get(restored[f"{prefix}vehicle"])
    assert vehicle_state is not None
    assert vehicle_state.state != "unavailable"


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
async def test_vehicle_missing_during_reload_restores_on_return(
    hass: HomeAssistant, client: Mock, scoped: bool
) -> None:
    """Restore unavailable entities when a retained vehicle is absent during reload."""
    vehicles = client.get_vehicles.return_value
    entry = await _set_up_entry(hass, scoped=scoped)

    prefix = f"{entry.entry_id}_vehicle_{FIRST}_"
    before = _entry_entity_ids(hass, entry.entry_id)
    assert f"{prefix}vehicle" in before

    # Reload while FIRST is temporarily absent from the API response.
    client.get_vehicles.return_value = [vehicles[1]]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    missing_state = hass.states.get(before[f"{prefix}vehicle"])
    assert missing_state is not None
    assert missing_state.state == "unavailable"

    # Returning on refresh 2 restores FIRST's entities without starting discovery.
    client.get_vehicles.return_value = vehicles
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _entry_entity_ids(hass, entry.entry_id) == before
    restored_state = hass.states.get(before[f"{prefix}vehicle"])
    assert restored_state is not None
    assert restored_state.state != "unavailable"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
