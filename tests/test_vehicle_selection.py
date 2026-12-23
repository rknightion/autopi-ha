"""Which vehicles an entry covers, and what the logs say about them."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.const import CONF_SELECTED_VEHICLES, DOMAIN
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


def _covered(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    return set(hass.data[DOMAIN][entry.entry_id]["coordinator"].data)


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
    assert _covered(hass, entry) == covered

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _covered(hass, entry) == covered


async def test_removing_the_last_selected_vehicle_covers_none(
    hass: HomeAssistant, client: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Losing the only selected vehicle never widens the entry."""
    entry = await _set_up(hass, [FIRST], 0)
    assert _covered(hass, entry) == {FIRST}

    client.get_vehicles.return_value = [_vehicle(SECOND, DEVICES[1])]
    await hass.data[DOMAIN][entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()
    assert _covered(hass, entry) == set()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _covered(hass, entry) == set()

    # The other vehicle is still only offered, and confirming it adds just that one.
    client.get_vehicles.return_value = [
        _vehicle(FIRST, DEVICES[0]),
        _vehicle(SECOND, DEVICES[1]),
    ]
    [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    assert _covered(hass, entry) == {SECOND}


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
    await hass.data[DOMAIN][entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()

    for expected in (
        "Failed to fetch events",
        "Failed to fetch data fields",
        "Failed to fetch recent stats",
        "Failed to fetch alerts",
        "no longer exist",
    ):
        assert expected in caplog.text
    _assert_no_ids_above_debug(caplog)
