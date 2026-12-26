"""Tests for the AutoPi config-entry diagnostics platform."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.const import (
    CONF_API_KEY,
    CONF_AUTO_ZERO_ENABLED,
    CONF_BASE_URL,
    CONF_DISCOVERY_ENABLED,
    CONF_SELECTED_VEHICLES,
    CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
    CONF_UPDATE_INTERVAL_FAST,
    DOMAIN,
)
from custom_components.autopi.exceptions import AutoPiAPIError
from custom_components.autopi.types import (
    AutoPiTrip,
    AutoPiVehicle,
    DataFieldValue,
    DeviceMostRecentPosition,
    RfidEvent,
    VehiclePosition,
)


@pytest.fixture
def diagnostics_client(mock_autopi_client: Mock) -> Iterator[Mock]:
    """Patch AutoPiClient so tests never perform live HTTP calls."""
    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        yield mock_autopi_client


def _build_sentinel_vehicles() -> list[AutoPiVehicle]:
    """Build two vehicles populated with representative sentinel sensitive fields."""
    return [
        AutoPiVehicle(
            id=987654,
            name="Sentinel Primary Car",
            license_plate="SNT-111",
            vin="SENTINELVIN000001",
            year=2022,
            type="EV",
            battery_voltage=12,
            devices=["deadbeef-1111-2222-3333-444455556661"],
            make_id=10,
            model_id=20,
        ),
        AutoPiVehicle(
            id=876543,
            name="Sentinel Second Van",
            license_plate="SNT-222",
            vin="SENTINELVIN000002",
            year=2023,
            type="ICE",
            battery_voltage=12,
            devices=["deadbeef-1111-2222-3333-444455556662"],
            make_id=11,
            model_id=21,
        ),
    ]


async def test_config_entry_diagnostics_endpoint_and_redaction(
    hass: HomeAssistant,
    diagnostics_client: Mock,
    hass_client,
    hass_ws_client,
) -> None:
    """Expose allowlisted config-entry diagnostics with zero sensitive data or live calls."""
    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)
    vehicles = _build_sentinel_vehicles()

    diagnostics_client.get_vehicles.return_value = vehicles
    diagnostics_client.get_fleet_alerts.side_effect = AutoPiAPIError("not found", status_code=404)

    async def _charging_sessions(vehicle_id: int, *_args):
        if vehicle_id == 987654:
            raise AutoPiAPIError("not found", status_code=404)
        return []

    diagnostics_client.get_charging_sessions.side_effect = _charging_sessions
    diagnostics_client.get_rfid_events.return_value = [
        RfidEvent(
            timestamp=now,
            status="accepted",
            token="rfid-sentinel-token",  # noqa: S106 - Synthetic sentinel value for redaction test.
            user_email="sentinel-driver@example.invalid",
            vehicle_id=987654,
        )
    ]
    diagnostics_client.get_most_recent_positions.return_value = [
        DeviceMostRecentPosition(
            device_id="deadbeef-1111-2222-3333-444455556661",
            unit_id="unit-sentinel-1",
            display_name="Sentinel Unit 1",
            last_communication=now,
            position=VehiclePosition(
                timestamp=now,
                latitude=51.50735,
                longitude=-0.12776,
                altitude=15.0,
                speed=12.5,
                course=90.0,
                num_satellites=8,
            ),
        )
    ]

    async def _data_fields(device_id: str, _vehicle_id: int) -> dict[str, DataFieldValue]:
        if device_id == "deadbeef-1111-2222-3333-444455556661":
            return {
                "obd.rpm.value": DataFieldValue(
                    field_prefix="obd.rpm",
                    field_name="value",
                    frequency=1.0,
                    value_type="float",
                    title="Engine RPM",
                    last_seen=now,
                    last_value=3141.59,
                    description="Sentinel RPM description",
                    last_update=now,
                ),
                "track.pos.loc": DataFieldValue(
                    field_prefix="track.pos",
                    field_name="loc",
                    frequency=0.5,
                    value_type="dict",
                    title="GPS Location",
                    last_seen=now,
                    last_value={"lat": 51.50735, "lon": -0.12776},
                    description="Sentinel location description",
                    last_update=now,
                ),
                "obd.custom_sentinel_pid.value": DataFieldValue(
                    field_prefix="obd.custom_sentinel_pid",
                    field_name="value",
                    frequency=0.1,
                    value_type="str",
                    title="Custom PID",
                    last_seen=now,
                    last_value="sentinel-raw-telemetry-secret",
                    description="Unmapped telemetry field",
                    last_update=now,
                ),
            }
        return {
            "std.battery_level.value": DataFieldValue(
                field_prefix="std.battery_level",
                field_name="value",
                frequency=0.2,
                value_type="int",
                title="Battery Level",
                last_seen=now,
                last_value=88,
                description="Battery level",
                last_update=now,
            )
        }

    diagnostics_client.get_data_fields.side_effect = _data_fields
    diagnostics_client.get_trips.return_value = (
        1,
        [
            AutoPiTrip(
                trip_id="trip-sentinel-uuid-1234",
                start_time=now,
                end_time=now,
                start_lat=51.50735,
                start_lng=-0.12776,
                start_address="10 Sentinel Street",
                end_lat=51.50835,
                end_lng=-0.12876,
                end_address="20 Private Avenue",
                vehicle_id=987654,
                duration_seconds=600,
                distance_km=5.4,
                state="completed",
            )
        ],
    )
    diagnostics_client.get_trips_page = AsyncMock(return_value={"count": 1, "results": []})

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Sentinel Account Title",
        data={
            CONF_API_KEY: "sentinel-api-token-99999",
            CONF_BASE_URL: "https://sentinel-host.example.invalid",
            CONF_SELECTED_VEHICLES: ["987654", "876543"],
        },
        options={
            CONF_UPDATE_INTERVAL_FAST: 2,
            CONF_DISCOVERY_ENABLED: False,
            CONF_AUTO_ZERO_ENABLED: True,
            CONF_SUPPRESS_ACCEL_WHEN_STATIONARY: False,
        },
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "diagnostics", {})
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    # Verify config-entry diagnostics handler is registered without per-device diagnostics.
    ws_client = await hass_ws_client(hass)
    await ws_client.send_json({"id": 1, "type": "diagnostics/get", "domain": DOMAIN})
    ws_resp = await ws_client.receive_json()
    assert ws_resp["success"] is True
    assert ws_resp["result"]["handlers"] == {"config_entry": True, "device": False}

    # Reset client mocks to prove downloading diagnostics makes zero live API calls.
    diagnostics_client.reset_mock()

    client = await hass_client()
    resp = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert resp.status == 200
    payload = await resp.json()

    assert diagnostics_client.get_vehicles.await_count == 0
    assert diagnostics_client.get_data_fields.await_count == 0
    assert diagnostics_client.get_most_recent_positions.await_count == 0
    assert diagnostics_client.get_trips.await_count == 0

    data = payload["data"]
    assert data["runtime_loaded"] is True
    assert data["config_entry"] == {
        "version": entry.version,
        "minor_version": entry.minor_version,
        "custom_base_url": True,
        "vehicle_selection_mode": "selected",
        "selected_vehicle_count": 2,
        "options": {
            "update_interval_fast": 2,
            "discovery_enabled": False,
            "auto_zero_enabled": True,
            "suppress_accel_when_stationary": False,
        },
    }

    assert set(data["coordinators"]) == {"base", "position", "trip"}
    for coord_summary in data["coordinators"].values():
        assert coord_summary["last_update_success"] is True
        assert coord_summary["update_interval_seconds"] == 120.0
        assert coord_summary["total_api_calls"] >= 1
        assert coord_summary["failed_api_calls"] >= 0
        assert 0.0 <= coord_summary["success_rate"] <= 100.0
        assert coord_summary["last_update_duration_seconds"] is not None
        assert coord_summary["last_exception_type"] is None

    assert "fleet_alerts" in data["unsupported_endpoints"]["global"]
    # Vehicles are sorted deterministically by ID internally ("876543" -> vehicle_0, "987654" -> vehicle_1).
    assert data["unsupported_endpoints"]["per_vehicle"] == {
        "vehicle_1": ["charging_sessions"],
    }

    assert data["summary"] == {
        "discovered_vehicle_count": 2,
        "selected_vehicle_count": 2,
        "total_device_count": 2,
    }

    assert len(data["vehicles"]) == 2
    by_index = {vehicle["vehicle_index"]: vehicle for vehicle in data["vehicles"]}

    assert by_index[0]["device_count"] == 1
    assert by_index[0]["data_fields"] == [
        {
            "field_id": "std.battery_level.value",
            "value_type": "int",
            "frequency": 0.2,
            "last_seen": "2026-12-26T12:00:00Z",
            "mapped_sensor": True,
        }
    ]

    assert by_index[1]["device_count"] == 1
    assert by_index[1]["has_position"] is True
    assert by_index[1]["trip_count"] == 1
    assert by_index[1]["data_field_count"] == 3
    assert by_index[1]["data_fields"] == [
        {
            "field_id": "obd.custom_sentinel_pid.value",
            "value_type": "str",
            "frequency": 0.1,
            "last_seen": "2026-12-26T12:00:00Z",
            "mapped_sensor": False,
        },
        {
            "field_id": "obd.rpm.value",
            "value_type": "float",
            "frequency": 1.0,
            "last_seen": "2026-12-26T12:00:00Z",
            "mapped_sensor": True,
        },
        {
            "field_id": "track.pos.loc",
            "value_type": "dict",
            "frequency": 0.5,
            "last_seen": "2026-12-26T12:00:00Z",
            "mapped_sensor": True,
        },
    ]

    serialized = json.dumps(data)
    sentinel_values = [
        "sentinel-api-token-99999",
        "sentinel-host.example.invalid",
        "Sentinel Account Title",
        "987654",
        "876543",
        "SENTINELVIN000001",
        "SENTINELVIN000002",
        "SNT-111",
        "SNT-222",
        "Sentinel Primary Car",
        "Sentinel Second Van",
        "deadbeef-1111-2222-3333-444455556661",
        "deadbeef-1111-2222-3333-444455556662",
        "unit-sentinel-1",
        "Sentinel Unit 1",
        "51.50735",
        "-0.12776",
        "51.50835",
        "-0.12876",
        "3141.59",
        "sentinel-raw-telemetry-secret",
        "Sentinel RPM description",
        "trip-sentinel-uuid-1234",
        "10 Sentinel Street",
        "20 Private Avenue",
        "sentinel-driver@example.invalid",
        "rfid-sentinel-token",
    ]
    for sentinel in sentinel_values:
        assert sentinel not in serialized, f"Sensitive sentinel leaked into diagnostics: {sentinel}"


async def test_config_entry_diagnostics_handles_failed_and_unloaded_state(
    hass: HomeAssistant,
    diagnostics_client: Mock,
    hass_client,
) -> None:
    """Handle failed coordinators without leaking exception strings and handle unloaded entries."""
    diagnostics_client.get_vehicles.return_value = [_build_sentinel_vehicles()[0]]
    diagnostics_client.get_trips.side_effect = RuntimeError(
        "https://sentinel-error-host.example.invalid/secret-path"
    )
    diagnostics_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "sentinel-api-token-99999"},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "diagnostics", {})
    await hass.async_block_till_done()

    client = await hass_client()
    resp = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert resp.status == 200
    payload = await resp.json()
    data = payload["data"]

    assert data["config_entry"]["custom_base_url"] is False
    assert data["config_entry"]["vehicle_selection_mode"] == "all"
    assert data["config_entry"]["selected_vehicle_count"] is None
    assert data["coordinators"]["trip"]["last_update_success"] is False
    assert data["coordinators"]["trip"]["last_exception_type"] == "UpdateFailed"
    assert "sentinel-error-host.example.invalid" not in json.dumps(data)

    # Unload the entry so runtime_data is removed, then confirm diagnostics still succeeds.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    unloaded_resp = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert unloaded_resp.status == 200
    unloaded_data = (await unloaded_resp.json())["data"]
    assert unloaded_data["runtime_loaded"] is False
    assert unloaded_data["coordinators"] == {}
    assert unloaded_data["vehicles"] == []
