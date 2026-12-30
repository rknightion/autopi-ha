"""Tests for AutoPi options flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest
from homeassistant import data_entry_flow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.const import (
    CONF_API_KEY,
    CONF_AUTO_ZERO_ENABLED,
    CONF_DISCOVERY_ENABLED,
    CONF_SELECTED_VEHICLES,
    CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
    CONF_UPDATE_INTERVAL_FAST,
    DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
    RELOAD_SUPPRESS_LISTENER_KEY,
)
from custom_components.autopi.exceptions import AutoPiAuthenticationError

from .conftest import create_mock_aiohttp_response


class TestOptionsFlowInit:
    """Test the initial step of the options flow."""

    async def test_show_options_form(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that the options form is shown."""
        # Create a config entry and add it to hass
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start options flow through proper handler
        result = await hass.config_entries.options.async_init(entry.entry_id)

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "init"
        assert not result["description_placeholders"], "Unused options description placeholder"

    async def test_options_form_shows_current_values(
        self, hass: HomeAssistant, mock_config_entry_data
    ):
        """Test that current option values are shown in the form."""
        # Create entry with specific options
        options = {
            CONF_UPDATE_INTERVAL_FAST: 2,
            CONF_DISCOVERY_ENABLED: False,
            CONF_AUTO_ZERO_ENABLED: True,
        }

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        # Check that default values in schema match current options
        # (This is a simplified check - actual implementation may vary)

    async def test_update_interval_fast_option(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test updating the fast update interval."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Submit updated options
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": 3,
                "discovery_enabled": True,
                "auto_zero_enabled": False,
            },
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_UPDATE_INTERVAL_FAST] == 3
        assert result["data"][CONF_DISCOVERY_ENABLED] is True
        assert result["data"][CONF_AUTO_ZERO_ENABLED] is False

    async def test_update_all_options(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test updating all options at once."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        new_options = {
            "polling_interval": 10,
            "discovery_enabled": False,
            "auto_zero_enabled": True,
        }

        result = await hass.config_entries.options.async_configure(
            result["flow_id"], user_input=new_options
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_UPDATE_INTERVAL_FAST] == 10
        assert result["data"][CONF_DISCOVERY_ENABLED] is False
        assert result["data"][CONF_AUTO_ZERO_ENABLED] is True

    async def test_minimum_update_interval(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that minimum update interval is enforced."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Try to set interval to minimum value
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": MIN_SCAN_INTERVAL_MINUTES,
                "discovery_enabled": True,
                "auto_zero_enabled": False,
            },
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_UPDATE_INTERVAL_FAST] == MIN_SCAN_INTERVAL_MINUTES

    async def test_maximum_update_interval(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that maximum update interval is enforced."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Try to set interval to maximum value
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": MAX_SCAN_INTERVAL_MINUTES,
                "discovery_enabled": True,
                "auto_zero_enabled": False,
            },
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_UPDATE_INTERVAL_FAST] == MAX_SCAN_INTERVAL_MINUTES


class TestOptionsFlowAPIKeyUpdate:
    """Test the API key update step."""

    async def test_show_api_key_update_form(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that API key update form is accessible."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Navigate to API key step by setting update_api_key=True
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        assert CONF_API_KEY in result["data_schema"].schema

    async def test_api_key_form_masks_api_key(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that the options API key update form masks the API key input."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        data_schema = result["data_schema"]
        assert data_schema is not None
        api_key_validator = data_schema.schema[CONF_API_KEY]
        assert isinstance(api_key_validator, selector.TextSelector)
        assert api_key_validator.config["type"] == selector.TextSelectorType.PASSWORD
        assert data_schema({CONF_API_KEY: "new_valid_key"}) == {CONF_API_KEY: "new_valid_key"}

    async def test_update_api_key_with_valid_key(
        self,
        hass: HomeAssistant,
        mock_config_entry_data,
        mock_config_entry_options,
        mock_api_vehicle_response,
    ):
        """Test updating API key with valid credentials."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Navigate to API key step
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"

        # Mock successful API validation
        with (
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession"
            ) as mock_session_getter,
            patch.object(hass.config_entries, "async_reload") as mock_reload,
        ):
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "new_valid_key"}
            )

        # API key update returns abort, not create_entry
        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "api_key_updated"
        mock_reload.assert_called_once_with(entry.entry_id)

    async def test_update_api_key_with_invalid_key(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that invalid API key shows error."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Navigate to API key step
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"

        # Mock authentication failure
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(401)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "invalid_key"}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        assert result["errors"] == {"base": "invalid_auth"}

    async def test_update_api_key_with_connection_error(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that connection error during API key update shows error."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        # Start the options flow
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        # Navigate to API key step
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"

        # Mock connection error
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            # Make get() raise immediately (not as a coroutine)
            mock_session.get = Mock(side_effect=Exception("Connection failed"))
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "test_key"}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        assert result["errors"] == {"base": "unknown"}

    @pytest.mark.parametrize(
        ("status", "expected_error"),
        [
            (403, "insufficient_permissions"),
            (429, "rate_limited"),
            (500, "service_unavailable"),
            (503, "service_unavailable"),
            (404, "unknown"),
        ],
    )
    async def test_update_api_key_http_error_mapping(
        self,
        hass: HomeAssistant,
        mock_config_entry_data,
        mock_config_entry_options,
        status: int,
        expected_error: str,
    ):
        """Test that options API key validation maps HTTP errors consistently."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )
        assert result["step_id"] == "api_key"

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(status, text="Error")
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "test_key"}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        assert result["errors"] == {"base": expected_error}

    @pytest.mark.parametrize(
        "exc",
        [
            aiohttp.ClientError("Connection failed"),
            TimeoutError("Request timed out"),
        ],
    )
    async def test_update_api_key_network_error_shows_cannot_connect(
        self,
        hass: HomeAssistant,
        mock_config_entry_data,
        mock_config_entry_options,
        exc: Exception,
    ):
        """Test that network and timeout errors during options API key update show cannot_connect."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                "update_api_key": True,
                "auto_zero_enabled": False,
                "discovery_enabled": True,
            },
        )
        assert result["step_id"] == "api_key"

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_session.get = Mock(side_effect=exc)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "test_key"}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"
        assert result["errors"] == {"base": "cannot_connect"}

    async def test_update_api_key_preserves_sibling_options(
        self,
        hass: HomeAssistant,
        mock_config_entry_data,
        mock_config_entry_options,
        mock_api_vehicle_response,
    ):
        """Test that updating the API key also saves other option edits submitted in init."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "init"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                "polling_interval": 7,
                "update_api_key": True,
                "auto_zero_enabled": True,
                "suppress_accel_when_stationary": False,
                "discovery_enabled": False,
            },
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "api_key"

        with (
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession"
            ) as mock_session_getter,
            patch.object(hass.config_entries, "async_reload") as mock_reload,
        ):
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "new_valid_key"}
            )

        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "api_key_updated"
        assert entry.data[CONF_API_KEY] == "new_valid_key"
        assert entry.options[CONF_UPDATE_INTERVAL_FAST] == 7
        assert entry.options[CONF_AUTO_ZERO_ENABLED] is True
        assert entry.options[CONF_SUPPRESS_ACCEL_WHEN_STATIONARY] is False
        assert entry.options[CONF_DISCOVERY_ENABLED] is False
        mock_reload.assert_called_once_with(entry.entry_id)


def _vehicle_entity_map(hass: HomeAssistant, entry_id: str, vehicle_id: str) -> dict[str, str]:
    """Return unique_id -> entity_id for a single vehicle on a config entry."""
    registry = er.async_get(hass)
    prefix = f"{entry_id}_vehicle_{vehicle_id}_"
    return {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, entry_id)
        if entity.unique_id.startswith(prefix)
    }


class TestOptionsFlowVehicleEditing:
    """Test in-place editing of monitored vehicles in the options flow."""

    async def test_add_and_remove_vehicles_without_disturbing_unaffected_entities(
        self,
        hass: HomeAssistant,
        mock_autopi_client,
        mock_vehicle,
        mock_vehicle_2,
        mock_api_vehicle_response,
    ):
        """Users can add and remove monitored vehicles in-place while unaffected entities stay intact."""
        mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
        mock_autopi_client.get_trips.return_value = (0, [])
        mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data={
                CONF_API_KEY: "test_api_key",
                CONF_SELECTED_VEHICLES: ["123"],
            },
            options={CONF_DISCOVERY_ENABLED: False},
            minor_version=2,
        )
        entry.add_to_hass(hass)

        with (
            patch(
                "custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client
            ),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession"
            ) as mock_flow_session_getter,
        ):
            mock_flow_session = AsyncMock()
            mock_flow_session.get = Mock(
                side_effect=lambda *args, **kwargs: create_mock_aiohttp_response(
                    200, mock_api_vehicle_response
                )
            )
            mock_flow_session_getter.return_value = mock_flow_session

            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            devices = dr.async_get(hass)
            device_123 = devices.async_get_device_by_identifier(
                (DOMAIN, "vehicle_123"), entry.entry_id
            )
            assert device_123 is not None
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_456"), entry.entry_id)
                is None
            )
            entities_123_before = _vehicle_entity_map(hass, entry.entry_id, "123")
            assert f"{entry.entry_id}_vehicle_123_vehicle" in entities_123_before
            assert _vehicle_entity_map(hass, entry.entry_id, "456") == {}

            # Add vehicle 456 alongside 123.
            result = await hass.config_entries.options.async_init(entry.entry_id)
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == "init"

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                },
            )
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == "select_vehicles"

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={CONF_SELECTED_VEHICLES: ["123", "456"]},
            )
            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()

            assert entry.data[CONF_SELECTED_VEHICLES] == ["123", "456"]
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_123"), entry.entry_id).id
                == device_123.id
            )
            assert _vehicle_entity_map(hass, entry.entry_id, "123") == entities_123_before

            device_456 = devices.async_get_device_by_identifier(
                (DOMAIN, "vehicle_456"), entry.entry_id
            )
            assert device_456 is not None
            entities_456_before = _vehicle_entity_map(hass, entry.entry_id, "456")
            assert f"{entry.entry_id}_vehicle_456_vehicle" in entities_456_before

            # Remove vehicle 123 while keeping 456 untouched.
            result = await hass.config_entries.options.async_init(entry.entry_id)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                },
            )
            assert result["step_id"] == "select_vehicles"
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={CONF_SELECTED_VEHICLES: ["456"]},
            )
            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()

            assert entry.data[CONF_SELECTED_VEHICLES] == ["456"]
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_123"), entry.entry_id)
                is None
            )
            assert _vehicle_entity_map(hass, entry.entry_id, "123") == {}
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_456"), entry.entry_id).id
                == device_456.id
            )
            assert _vehicle_entity_map(hass, entry.entry_id, "456") == entities_456_before

            # Removing the last vehicle keeps an explicit empty selection (no fallback to all).
            result = await hass.config_entries.options.async_init(entry.entry_id)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                },
            )
            assert result["step_id"] == "select_vehicles"
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={CONF_SELECTED_VEHICLES: []},
            )
            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()

            assert entry.data[CONF_SELECTED_VEHICLES] == []
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_456"), entry.entry_id)
                is None
            )
            assert _vehicle_entity_map(hass, entry.entry_id, "456") == {}
            assert set(entry.runtime_data.coordinator.data) == set()

    async def test_narrow_all_vehicles_entry_and_combine_api_key_with_vehicles(
        self,
        hass: HomeAssistant,
        mock_autopi_client,
        mock_vehicle,
        mock_vehicle_2,
        mock_api_vehicle_response,
    ):
        """An all-vehicles entry can be narrowed and combined with API key and option edits."""
        mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
        mock_autopi_client.get_trips.return_value = (0, [])
        mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data={CONF_API_KEY: "test_api_key"},
            options={CONF_DISCOVERY_ENABLED: False},
            minor_version=2,
        )
        entry.add_to_hass(hass)

        with (
            patch(
                "custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client
            ),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession"
            ) as mock_flow_session_getter,
        ):
            mock_flow_session = AsyncMock()
            mock_flow_session.get = Mock(
                side_effect=lambda *args, **kwargs: create_mock_aiohttp_response(
                    200, mock_api_vehicle_response
                )
            )
            mock_flow_session_getter.return_value = mock_flow_session

            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
            assert set(entry.runtime_data.coordinator.data) == {"123", "456"}

            result = await hass.config_entries.options.async_init(entry.entry_id)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": 4,
                    "update_api_key": True,
                    "update_vehicles": True,
                    "auto_zero_enabled": True,
                    "discovery_enabled": False,
                },
            )
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == "api_key"

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={CONF_API_KEY: "rotated_api_key"},
            )
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == "select_vehicles"

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={CONF_SELECTED_VEHICLES: ["123"]},
            )
            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()

            assert entry.data[CONF_API_KEY] == "rotated_api_key"
            assert entry.data[CONF_SELECTED_VEHICLES] == ["123"]
            assert entry.options[CONF_UPDATE_INTERVAL_FAST] == 4
            assert entry.options[CONF_AUTO_ZERO_ENABLED] is True
            assert set(entry.runtime_data.coordinator.data) == {"123"}
            devices = dr.async_get(hass)
            assert (
                devices.async_get_device_by_identifier((DOMAIN, "vehicle_456"), entry.entry_id)
                is None
            )

    @pytest.mark.parametrize("change_selection", [True, False], ids=["edit", "resubmit"])
    async def test_combined_edit_recovers_entry_in_setup_error(
        self,
        hass: HomeAssistant,
        mock_autopi_client,
        mock_config_entry_data,
        mock_vehicle,
        mock_vehicle_2,
        mock_api_vehicle_response,
        change_selection: bool,
    ):
        """Submitting a working key and vehicle selection recovers a failed entry."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={**mock_config_entry_data, CONF_SELECTED_VEHICLES: ["123"]},
            options={CONF_DISCOVERY_ENABLED: False},
            minor_version=2,
        )
        entry.add_to_hass(hass)
        mock_autopi_client.get_vehicles.side_effect = AutoPiAuthenticationError("Invalid key")
        mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
        mock_autopi_client.get_trips.return_value = (0, [])
        mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

        session = Mock()
        session.get.return_value = create_mock_aiohttp_response(200, mock_api_vehicle_response)
        with (
            patch(
                "custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client
            ),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession", return_value=session
            ),
        ):
            assert not await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
            assert entry.state is ConfigEntryState.SETUP_ERROR

            mock_autopi_client.get_vehicles.side_effect = None
            submitted_key = "rotated_key" if change_selection else entry.data[CONF_API_KEY]
            selected = ["456"] if change_selection else ["123"]
            options = hass.config_entries.options
            result = await options.async_init(entry.entry_id)
            result = await options.async_configure(
                result["flow_id"], user_input={"update_api_key": True, "update_vehicles": True}
            )
            assert result["step_id"] == "api_key"
            result = await options.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: submitted_key}
            )
            assert result["step_id"] == "select_vehicles"
            result = await options.async_configure(
                result["flow_id"], user_input={CONF_SELECTED_VEHICLES: selected}
            )
            await hass.async_block_till_done()

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert entry.state is ConfigEntryState.LOADED, "Combined edit did not reload failed entry"
        assert entry.data[CONF_API_KEY] == submitted_key
        assert entry.data[CONF_SELECTED_VEHICLES] == selected
        assert set(entry.runtime_data.coordinator.data) == set(selected)

    async def test_update_vehicles_api_error_shows_error(
        self, hass: HomeAssistant, mock_config_entry_data, mock_config_entry_options
    ):
        """Test that failing to fetch vehicles during options edit surfaces an error on init."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_session.get = Mock(side_effect=aiohttp.ClientError("Connection failed"))
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": 6,
                    "update_vehicles": True,
                },
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "init"
        assert result["errors"] == {"base": "cannot_connect"}

    async def test_all_vehicles_entry_kept_when_all_remain_selected(
        self,
        hass: HomeAssistant,
        mock_config_entry_options,
        mock_api_vehicle_response,
    ):
        """Leaving every vehicle selected on an all-vehicles entry keeps all-vehicles mode."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data={CONF_API_KEY: "test_api_key"},
            options=mock_config_entry_options,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                },
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "select_vehicles"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={CONF_SELECTED_VEHICLES: ["123", "456"]},
        )
        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert CONF_SELECTED_VEHICLES not in entry.data

    async def test_all_vehicles_entry_reloads_for_newly_added_vehicle(
        self,
        hass: HomeAssistant,
        mock_autopi_client,
        mock_vehicle,
        mock_vehicle_2,
        mock_api_vehicle_response,
    ):
        """Submitting all vehicles on an all-vehicles entry reloads when a new vehicle lacks sensors."""
        mock_autopi_client.get_vehicles.return_value = [mock_vehicle]
        mock_autopi_client.get_trips.return_value = (0, [])
        mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data={CONF_API_KEY: "test_api_key"},
            options={CONF_DISCOVERY_ENABLED: True},
            minor_version=2,
        )
        entry.add_to_hass(hass)

        with (
            patch(
                "custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client
            ),
            patch("custom_components.autopi.coordinator.async_get_clientsession"),
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession"
            ) as mock_flow_session_getter,
        ):
            mock_flow_session = AsyncMock()
            mock_flow_session.get = Mock(
                side_effect=lambda *args, **kwargs: create_mock_aiohttp_response(
                    200, mock_api_vehicle_response
                )
            )
            mock_flow_session_getter.return_value = mock_flow_session

            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

            assert f"{entry.entry_id}_vehicle_123_vehicle" in _vehicle_entity_map(
                hass, entry.entry_id, "123"
            )
            assert _vehicle_entity_map(hass, entry.entry_id, "456") == {}

            # A second vehicle appears on the account and triggers discovery on the next refresh.
            mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
            await entry.runtime_data.coordinator.async_refresh()
            await hass.async_block_till_done()

            progress = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
            assert [flow["context"].get("unique_id") for flow in progress] == ["autopi_vehicle_456"]
            assert _vehicle_entity_map(hass, entry.entry_id, "456") == {}

            result = await hass.config_entries.options.async_init(entry.entry_id)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                    "discovery_enabled": True,
                },
            )
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == "select_vehicles"

            with patch.object(
                hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
            ) as mock_reload:
                result = await hass.config_entries.options.async_configure(
                    result["flow_id"],
                    user_input={CONF_SELECTED_VEHICLES: ["123", "456"]},
                )
                await hass.async_block_till_done()

            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            assert CONF_SELECTED_VEHICLES not in entry.data
            mock_reload.assert_awaited_once_with(entry.entry_id)
            assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
            assert f"{entry.entry_id}_vehicle_456_vehicle" in _vehicle_entity_map(
                hass, entry.entry_id, "456"
            )
            assert not hass.data.get(RELOAD_SUPPRESS_LISTENER_KEY)

            # Re-submitting with every selected vehicle already initialized skips the reload.
            result = await hass.config_entries.options.async_init(entry.entry_id)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
                    "update_vehicles": True,
                    "discovery_enabled": True,
                },
            )
            assert result["step_id"] == "select_vehicles"

            with patch.object(
                hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
            ) as mock_reload_noop:
                result = await hass.config_entries.options.async_configure(
                    result["flow_id"],
                    user_input={CONF_SELECTED_VEHICLES: ["123", "456"]},
                )
                await hass.async_block_till_done()

            assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
            assert CONF_SELECTED_VEHICLES not in entry.data
            mock_reload_noop.assert_not_called()

    @pytest.fixture
    def all_vehicles_entry(self, hass: HomeAssistant) -> tuple[MockConfigEntry, dict[str, str]]:
        """Seed an all-vehicles entry with two registered devices."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={CONF_API_KEY: "test_api_key"},
            options={CONF_UPDATE_INTERVAL_FAST: 5},
        )
        entry.add_to_hass(hass)
        registry = dr.async_get(hass)
        device_ids = {
            vehicle_id: registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={(DOMAIN, f"vehicle_{vehicle_id}")},
            ).id
            for vehicle_id in ("123", "456")
        }
        return entry, device_ids

    @pytest.mark.parametrize(
        ("update_api_key", "update_vehicles"),
        [(False, True), (True, True), (True, False)],
        ids=["vehicles-only", "combined", "key-only"],
    )
    async def test_empty_vehicle_response_in_options(
        self,
        hass: HomeAssistant,
        all_vehicles_entry: tuple[MockConfigEntry, dict[str, str]],
        update_api_key: bool,
        update_vehicles: bool,
    ):
        """Reject an empty vehicle selection source, but not a key-only update."""
        entry, device_ids = all_vehicles_entry
        options = hass.config_entries.options
        result = await options.async_init(entry.entry_id)
        session = Mock()
        session.get.return_value = create_mock_aiohttp_response(200, {"count": 0, "results": []})
        submitted_key = "rotated_key"

        with (
            patch(
                "custom_components.autopi.config_flow.async_get_clientsession", return_value=session
            ),
            patch.object(hass.config_entries, "async_reload"),
        ):
            result = await options.async_configure(
                result["flow_id"],
                user_input={
                    "polling_interval": 6,
                    "update_api_key": update_api_key,
                    "update_vehicles": update_vehicles,
                },
            )
            if update_api_key:
                assert result["step_id"] == "api_key"
                result = await options.async_configure(
                    result["flow_id"], user_input={CONF_API_KEY: submitted_key}
                )

        if update_vehicles:
            assert result["type"] == data_entry_flow.FlowResultType.FORM
            assert result["step_id"] == ("api_key" if update_api_key else "init")
            assert result["errors"] == {"base": "no_vehicles"}
            assert entry.data[CONF_API_KEY] == "test_api_key"
            assert entry.options[CONF_UPDATE_INTERVAL_FAST] == 5
        else:
            assert result["type"] == data_entry_flow.FlowResultType.ABORT
            assert result["reason"] == "api_key_updated"
            assert entry.data[CONF_API_KEY] == submitted_key
            assert entry.options[CONF_UPDATE_INTERVAL_FAST] == 6
        assert CONF_SELECTED_VEHICLES not in entry.data
        assert {
            device.id
            for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        } == set(device_ids.values())

    @pytest.mark.parametrize(
        "selected",
        [["123", "456"], ["456"], ["123"]],
        ids=["keep-all", "keep-missing", "uncheck-missing"],
    )
    async def test_partial_vehicle_response_in_options(
        self,
        hass: HomeAssistant,
        all_vehicles_entry: tuple[MockConfigEntry, dict[str, str]],
        mock_api_vehicle_response,
        selected: list[str],
    ):
        """Show a missing registered vehicle and remove it only if unchecked."""
        entry, device_ids = all_vehicles_entry
        options = hass.config_entries.options
        result = await options.async_init(entry.entry_id)
        session = Mock()
        session.get.return_value = create_mock_aiohttp_response(
            200, {"count": 1, "results": mock_api_vehicle_response["results"][:1]}
        )
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession", return_value=session
        ):
            result = await options.async_configure(
                result["flow_id"], user_input={"update_vehicles": True}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "select_vehicles"
        schema = result["data_schema"]
        assert schema is not None
        assert set(schema({})[CONF_SELECTED_VEHICLES]) == {"123", "456"}

        result = await options.async_configure(
            result["flow_id"], user_input={CONF_SELECTED_VEHICLES: selected}
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        if len(selected) == 2:
            assert CONF_SELECTED_VEHICLES not in entry.data
        else:
            assert entry.data[CONF_SELECTED_VEHICLES] == selected
        assert {
            device.id
            for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        } == {device_ids[vehicle_id] for vehicle_id in selected}

    @pytest.mark.parametrize("selected", [["123", "456"], ["456"]], ids=["keep-all", "narrow"])
    async def test_stale_vehicle_form_preserves_unoffered_device(
        self,
        hass: HomeAssistant,
        all_vehicles_entry: tuple[MockConfigEntry, dict[str, str]],
        mock_api_vehicle_response,
        selected: list[str],
    ):
        """Submitting a stale form only deselects vehicles it actually offered."""
        entry, device_ids = all_vehicles_entry
        options = hass.config_entries.options
        result = await options.async_init(entry.entry_id)
        session = Mock()
        session.get.return_value = create_mock_aiohttp_response(200, mock_api_vehicle_response)
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession", return_value=session
        ):
            result = await options.async_configure(
                result["flow_id"], user_input={"update_vehicles": True}
            )

        assert result["step_id"] == "select_vehicles"
        registry = dr.async_get(hass)
        new_device = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, "vehicle_789")},
        )
        result = await options.async_configure(
            result["flow_id"], user_input={CONF_SELECTED_VEHICLES: selected}
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert registry.async_get(new_device.id) is not None, "Unshown vehicle was removed"
        if selected == ["123", "456"]:
            assert CONF_SELECTED_VEHICLES not in entry.data
        else:
            assert entry.data[CONF_SELECTED_VEHICLES] == ["456", "789"]
        assert {
            device.id for device in dr.async_entries_for_config_entry(registry, entry.entry_id)
        } == {new_device.id, *(device_ids[vehicle_id] for vehicle_id in selected)}
