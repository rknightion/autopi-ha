"""Tests for AutoPi config flow."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector
from probatio import to_field_list
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.config_flow import AutoPiConfigFlow
from custom_components.autopi.const import (
    CONF_API_KEY,
    CONF_BASE_URL,
    CONF_SELECTED_VEHICLES,
    DEFAULT_BASE_URL,
    DOMAIN,
    RELOAD_SUPPRESS_LISTENER_KEY,
)

from .conftest import create_mock_aiohttp_response


def test_importing_config_flow_preserves_aiohttp_debug_logging():
    """The first config flow import respects debug logging configured before import."""
    probe = dedent("""\
        import logging

        logging.getLogger("custom_components.autopi").setLevel(logging.DEBUG)
        logger = logging.getLogger("aiohttp")
        logger.setLevel(logging.DEBUG)
        logger.propagate = True

        import custom_components.autopi.config_flow

        assert (logger.level, logger.propagate) == (logging.DEBUG, True), (
            "Config flow import changed the aiohttp logger"
        )
        """)
    result = subprocess.run(  # noqa: S603 - run the current interpreter with a fixed probe
        [sys.executable, "-c", probe],
        cwd=Path(__file__).resolve().parents[1],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


class TestConfigFlowUserStep:
    """Test the user step of the config flow."""

    async def test_show_form(self, hass: HomeAssistant):
        """Test that the form is shown to the user."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        result = await flow.async_step_user()

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {}
        assert CONF_API_KEY in result["data_schema"].schema
        assert CONF_BASE_URL in result["data_schema"].schema

    async def test_user_form_masks_api_key(self, hass: HomeAssistant):
        """Test that the user form uses a password text selector for the API key."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        result = await flow.async_step_user()

        data_schema = result["data_schema"]
        assert data_schema is not None
        api_key_validator = data_schema.schema[CONF_API_KEY]
        assert isinstance(api_key_validator, selector.TextSelector)
        assert api_key_validator.config["type"] == selector.TextSelectorType.PASSWORD
        assert data_schema({CONF_API_KEY: "test_api_key"}) == {
            CONF_API_KEY: "test_api_key",
            CONF_BASE_URL: DEFAULT_BASE_URL,
        }

    async def test_valid_api_key_proceeds_to_vehicle_selection(
        self, hass: HomeAssistant, mock_api_vehicle_response
    ):
        """Test that valid API key proceeds to vehicle selection."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        # Mock the API response
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)  # Return value, not AsyncMock
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_api_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "select_vehicles"
        assert flow._api_key == "test_api_key"
        assert len(flow._vehicles) == 2

    async def test_invalid_api_key_shows_error(self, hass: HomeAssistant):
        """Test that invalid API key shows authentication error."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        # Mock authentication failure
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(401)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "invalid_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "invalid_auth"}

    async def test_connection_error_preserves_custom_base_url(self, hass: HomeAssistant):
        """The connection error form keeps the submitted URL, but not the API key."""
        manager = hass.config_entries.flow
        result = await manager.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        custom_url = "https://api.autopi.example/custom/"

        session = Mock()
        session.get.side_effect = aiohttp.ClientError("Connection failed")
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession", return_value=session
        ):
            result = await manager.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "test_key", CONF_BASE_URL: custom_url}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "cannot_connect"}
        serialized = to_field_list(result["data_schema"], custom_serializer=cv.custom_serializer)
        assert isinstance(serialized, list)
        fields = {field["name"]: field for field in serialized}
        assert fields[CONF_BASE_URL].get("description", {}).get("suggested_value") == custom_url, (
            "Retry form lost the submitted base URL"
        )
        assert "suggested_value" not in fields[CONF_API_KEY].get("description", {})
        assert "default" not in fields[CONF_API_KEY]

    async def test_no_vehicles_aborts_flow(self, hass: HomeAssistant):
        """Test that no vehicles found aborts the flow."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        # Mock empty vehicle response
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, {"count": 0, "results": []})
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "no_vehicles"

    async def test_api_error_shows_error(self, hass: HomeAssistant):
        """Test that HTTP 500 server error shows service_unavailable error."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        # Mock HTTP 500 server error
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(500, text="Internal Server Error")
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "service_unavailable"}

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
    async def test_http_error_mapping(self, hass: HomeAssistant, status: int, expected_error: str):
        """Test HTTP status codes map to distinct user-facing errors."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(status, text="Error")
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": expected_error}

    async def test_timeout_error_shows_cannot_connect(self, hass: HomeAssistant):
        """Test that request timeout shows cannot_connect error."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_session.get = Mock(side_effect=TimeoutError("Timed out"))
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "cannot_connect"}

    async def test_unexpected_error_shows_unknown_error(self, hass: HomeAssistant):
        """Test that unexpected errors show unknown error."""
        flow = AutoPiConfigFlow()
        flow.hass = hass

        # Mock unexpected error
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            # Make get() raise immediately (not as a coroutine)
            mock_session.get = Mock(side_effect=RuntimeError("Unexpected error"))
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_user(
                {CONF_API_KEY: "test_key", CONF_BASE_URL: DEFAULT_BASE_URL}
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "unknown"}

    async def test_duplicate_entry_aborts(self, hass: HomeAssistant, mock_api_vehicle_response):
        """Test that configuring a duplicate API key and base URL aborts."""
        existing = MockConfigEntry(
            domain=DOMAIN,
            data={CONF_API_KEY: "test_api_key", CONF_BASE_URL: DEFAULT_BASE_URL},
        )
        existing.add_to_hass(hass)

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                {CONF_API_KEY: "test_api_key", CONF_BASE_URL: f"{DEFAULT_BASE_URL}/"},
            )

        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "already_configured"

    async def test_distinct_api_key_proceeds(self, hass: HomeAssistant, mock_api_vehicle_response):
        """Test that a distinct API key is allowed when another entry exists."""
        existing = MockConfigEntry(
            domain=DOMAIN,
            data={CONF_API_KEY: "first_api_key", CONF_BASE_URL: DEFAULT_BASE_URL},
        )
        existing.add_to_hass(hass)

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": config_entries.SOURCE_USER},
                data={CONF_API_KEY: "second_api_key", CONF_BASE_URL: DEFAULT_BASE_URL},
            )

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "select_vehicles"


class TestConfigFlowVehicleSelection:
    """Test the vehicle selection step."""

    async def test_show_vehicle_selection_form(
        self, hass: HomeAssistant, mock_vehicle, mock_vehicle_2
    ):
        """Test that vehicle selection form is shown."""
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow._api_key = "test_key"
        flow._vehicles = [mock_vehicle, mock_vehicle_2]

        result = await flow.async_step_select_vehicles()

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "select_vehicles"
        assert CONF_SELECTED_VEHICLES in result["data_schema"].schema

    async def test_select_all_vehicles_creates_entry(
        self, hass: HomeAssistant, mock_vehicle, mock_vehicle_2
    ):
        """Test selecting all vehicles creates config entry."""
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow._api_key = "test_key"
        flow._base_url = DEFAULT_BASE_URL
        flow._vehicles = [mock_vehicle, mock_vehicle_2]

        result = await flow.async_step_select_vehicles({CONF_SELECTED_VEHICLES: ["123", "456"]})

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["title"] == "AutoPi"
        assert result["data"][CONF_API_KEY] == "test_key"
        assert result["data"][CONF_BASE_URL] == DEFAULT_BASE_URL
        assert result["data"][CONF_SELECTED_VEHICLES] == ["123", "456"]

    async def test_select_specific_vehicles_creates_entry(
        self, hass: HomeAssistant, mock_vehicle, mock_vehicle_2
    ):
        """Test selecting specific vehicles creates config entry."""
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow._api_key = "test_key"
        flow._base_url = DEFAULT_BASE_URL
        flow._vehicles = [mock_vehicle, mock_vehicle_2]

        result = await flow.async_step_select_vehicles(
            {CONF_SELECTED_VEHICLES: ["123"]}  # Only first vehicle
        )

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_SELECTED_VEHICLES] == ["123"]

    async def test_select_no_vehicles_creates_entry(
        self, hass: HomeAssistant, mock_vehicle, mock_vehicle_2
    ):
        """Test selecting no vehicles still creates entry (user might add later)."""
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow._api_key = "test_key"
        flow._base_url = DEFAULT_BASE_URL
        flow._vehicles = [mock_vehicle, mock_vehicle_2]

        result = await flow.async_step_select_vehicles({CONF_SELECTED_VEHICLES: []})

        assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
        # No key is how an entry stores "every vehicle" (issue #727).
        assert CONF_SELECTED_VEHICLES not in result["data"]


class TestConfigFlowReauth:
    """Test the reauth flow."""

    async def test_reauth_flow_shows_form(self, hass: HomeAssistant, mock_config_entry_data):
        """Test that reauth flow shows the form."""
        # Create an existing config entry
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )

        flow = AutoPiConfigFlow()
        flow.hass = hass

        result = await flow.async_step_reauth({"entry_id": entry.entry_id})

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"

    async def test_reauth_form_masks_api_key(self, hass: HomeAssistant, mock_config_entry_data):
        """Test that the reauth confirmation form masks the API key input."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            entry_id="test_entry",
            unique_id="test_unique_id",
        )
        entry.add_to_hass(hass)

        flow = AutoPiConfigFlow()
        flow.hass = hass

        result = await flow.async_step_reauth({"entry_id": entry.entry_id})

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"
        data_schema = result["data_schema"]
        assert data_schema is not None
        api_key_validator = data_schema.schema[CONF_API_KEY]
        assert isinstance(api_key_validator, selector.TextSelector)
        assert api_key_validator.config["type"] == selector.TextSelectorType.PASSWORD
        assert data_schema({CONF_API_KEY: "new_valid_key"}) == {CONF_API_KEY: "new_valid_key"}

    async def test_reauth_with_valid_key_updates_entry(
        self, hass: HomeAssistant, mock_config_entry_data, mock_api_vehicle_response
    ):
        """Test that reauth with valid key updates the entry."""
        # Create an existing config entry and add it to hass
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )
        # Add entry to hass
        hass.config_entries._entries[entry.entry_id] = entry

        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {"entry_id": entry.entry_id}

        # Initialize reauth
        await flow.async_step_reauth({"entry_id": entry.entry_id})

        # Mock the API response and async_reload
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
            mock_reload.return_value = None

            result = await flow.async_step_reauth_confirm({CONF_API_KEY: "new_valid_key"})

        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "reauth_successful"

    async def test_reauth_with_invalid_key_shows_error(
        self, hass: HomeAssistant, mock_config_entry_data
    ):
        """Test that reauth with invalid key shows error."""
        # Create an existing config entry and add it to hass
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )
        # Add entry to hass
        hass.config_entries._entries[entry.entry_id] = entry

        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {"entry_id": entry.entry_id}

        # Initialize reauth
        await flow.async_step_reauth({"entry_id": entry.entry_id})

        # Mock authentication failure
        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(401)
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_reauth_confirm({CONF_API_KEY: "invalid_key"})

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"
        assert result["errors"] == {"base": "invalid_auth"}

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
    async def test_reauth_http_error_mapping(
        self,
        hass: HomeAssistant,
        mock_config_entry_data,
        status: int,
        expected_error: str,
    ):
        """Test that reauth maps HTTP errors consistently with initial setup."""
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )
        hass.config_entries._entries[entry.entry_id] = entry

        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {"entry_id": entry.entry_id}
        await flow.async_step_reauth({"entry_id": entry.entry_id})

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_response = create_mock_aiohttp_response(status, text="Error")
            mock_session.get = Mock(return_value=mock_response)
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_reauth_confirm({CONF_API_KEY: "new_key"})

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"
        assert result["errors"] == {"base": expected_error}

    async def test_reauth_connection_error_shows_cannot_connect(
        self, hass: HomeAssistant, mock_config_entry_data
    ):
        """Test that connection errors during reauth show cannot_connect."""
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )
        hass.config_entries._entries[entry.entry_id] = entry

        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {"entry_id": entry.entry_id}
        await flow.async_step_reauth({"entry_id": entry.entry_id})

        with patch(
            "custom_components.autopi.config_flow.async_get_clientsession"
        ) as mock_session_getter:
            mock_session = AsyncMock()
            mock_session.get = Mock(side_effect=aiohttp.ClientError("Connection failed"))
            mock_session_getter.return_value = mock_session

            result = await flow.async_step_reauth_confirm({CONF_API_KEY: "new_key"})

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"
        assert result["errors"] == {"base": "cannot_connect"}


class TestConfigFlowDiscovery:
    """Test the discovery flow."""

    async def test_discovery_flow_shows_confirmation(self, hass: HomeAssistant):
        """Test that discovery flow shows confirmation form."""
        entry = MockConfigEntry(domain=DOMAIN)
        entry.add_to_hass(hass)
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {}

        discovery_info = {
            "vehicle_id": "789",
            "vehicle_name": "New Vehicle",
            "license_plate": "NEW123",
            "entry_id": entry.entry_id,
        }

        result = await flow.async_step_discovery(discovery_info)

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "discovery_confirm"

    async def test_discovery_confirm_adds_vehicle(
        self, hass: HomeAssistant, mock_config_entry_data
    ):
        """Test that confirming discovery adds vehicle to existing entry."""
        # Create an existing config entry
        entry = config_entries.ConfigEntry(
            version=1,
            minor_version=0,
            domain=DOMAIN,
            title="AutoPi",
            data=mock_config_entry_data,
            source=config_entries.SOURCE_USER,
            entry_id="test_entry",
            discovery_keys={},
            options={},
            subentries_data={},
            unique_id="test_unique_id",
        )

        # Add entry to hass
        hass.config_entries._entries[entry.entry_id] = entry

        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {}

        discovery_info = {
            "vehicle_id": "789",
            "vehicle_name": "New Vehicle",
            "license_plate": "NEW123",
            "entry_id": entry.entry_id,
        }

        # Start discovery
        await flow.async_step_discovery(discovery_info)

        # Confirm discovery
        with patch.object(hass.config_entries, "async_reload") as mock_reload:
            mock_reload.return_value = None
            result = await flow.async_step_discovery_confirm({"confirm": True})

        assert result["type"] == data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "vehicle_added"

    async def test_discovery_decline_shows_form(self, hass: HomeAssistant):
        """Test that declining discovery shows form again (for user to choose)."""
        entry = MockConfigEntry(domain=DOMAIN)
        entry.add_to_hass(hass)
        flow = AutoPiConfigFlow()
        flow.hass = hass
        flow.context = {}

        discovery_info = {
            "vehicle_id": "789",
            "vehicle_name": "New Vehicle",
            "license_plate": "NEW123",
            "entry_id": entry.entry_id,
        }

        # Start discovery
        await flow.async_step_discovery(discovery_info)

        # When no user input, it shows the form
        result = await flow.async_step_discovery_confirm(None)

        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "discovery_confirm"

    @pytest.mark.skip(
        reason="Complex Home Assistant internals - unique_id checking requires full flow manager setup"
    )
    async def test_discovery_already_configured_aborts(
        self, hass: HomeAssistant, mock_config_entry_data
    ):
        """Test that discovering already configured vehicle aborts."""
        # Note: This test requires complex Home Assistant flow manager setup
        # to properly test unique_id abort functionality


async def test_discovery_confirm_keeps_an_all_vehicles_entry(hass: HomeAssistant):
    """Confirming a discovery must not narrow an entry that covers every vehicle."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_KEY: "test_api_key"})
    entry.add_to_hass(hass)
    flow = AutoPiConfigFlow()
    flow.hass = hass
    flow.context = {}
    await flow.async_step_discovery(
        {
            "vehicle_id": "789",
            "vehicle_name": "New Vehicle",
            "entry_id": entry.entry_id,
        }
    )

    with patch.object(hass.config_entries, "async_reload", AsyncMock()) as reload:
        result = await flow.async_step_discovery_confirm({})

    assert result["reason"] == "vehicle_added"
    assert CONF_SELECTED_VEHICLES not in entry.data
    reload.assert_awaited_once_with(entry.entry_id)


async def test_discovery_confirm_reloads_loaded_entry_once(
    hass: HomeAssistant,
    mock_autopi_client,
    mock_vehicle,
    mock_vehicle_2,
):
    """Confirming discovery on a loaded entry reloads once without a second listener reload."""
    mock_autopi_client.get_vehicles.return_value = [mock_vehicle]
    mock_autopi_client.get_trips.return_value = (0, [])
    mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AutoPi",
        data={
            CONF_API_KEY: "test_api_key",
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_SELECTED_VEHICLES: ["123"],
        },
        minor_version=2,
    )
    entry.add_to_hass(hass)

    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_DISCOVERY},
            data={
                "vehicle_id": "456",
                "vehicle_name": "Second Vehicle",
                "entry_id": entry.entry_id,
            },
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "discovery_confirm"

        mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
        with patch.object(
            hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
        ) as mock_reload:
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], user_input={}
            )
            await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "vehicle_added"
    assert entry.data[CONF_SELECTED_VEHICLES] == ["123", "456"]
    mock_reload.assert_awaited_once_with(entry.entry_id)
    assert not hass.data.get(RELOAD_SUPPRESS_LISTENER_KEY)


@pytest.mark.parametrize("remove_entry", [False, True], ids=["rotated-key", "removed-entry"])
async def test_pending_discovery_stays_bound_to_its_entry(
    hass: HomeAssistant,
    mock_autopi_client,
    mock_config_entry_data,
    mock_vehicle,
    mock_vehicle_2,
    remove_entry: bool,
):
    """A discovery raised by polling can only change the entry that found the vehicle."""
    mock_autopi_client.get_vehicles.return_value = [mock_vehicle]
    mock_autopi_client.get_trips.return_value = (0, [])
    mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**mock_config_entry_data, CONF_SELECTED_VEHICLES: ["123"]},
        minor_version=2,
    )
    entry.add_to_hass(hass)
    manager = hass.config_entries.flow

    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client),
        patch("custom_components.autopi.coordinator.async_get_clientsession"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        mock_autopi_client.get_vehicles.return_value = [mock_vehicle, mock_vehicle_2]
        with patch.object(manager, "async_init", wraps=manager.async_init) as init_discovery:
            await entry.runtime_data.coordinator.async_refresh()
        (pending,) = manager.async_progress_by_handler(DOMAIN)

        if remove_entry:
            await hass.config_entries.async_remove(entry.entry_id)
        else:
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_API_KEY: "new_key"}
            )
        await hass.async_block_till_done()

        result = await manager.async_configure(pending["flow_id"], user_input={})
        await hass.async_block_till_done()

    assert hass.config_entries.async_entries(DOMAIN) == ([] if remove_entry else [entry]), (
        "Pending discovery must not create another AutoPi entry"
    )
    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    if remove_entry:
        assert result["reason"] == "entry_not_found"
    else:
        assert result["reason"] == "vehicle_added"
        assert entry.data[CONF_API_KEY] == "new_key"
        assert entry.data[CONF_SELECTED_VEHICLES] == ["123", "456"]

    init_discovery.assert_awaited_once()
    discovery_data = init_discovery.await_args.kwargs["data"]
    assert discovery_data["entry_id"] == entry.entry_id
    assert CONF_API_KEY not in discovery_data
    assert CONF_BASE_URL not in discovery_data


async def test_pending_discovery_without_entry_id_aborts(hass: HomeAssistant):
    """Discovery data from before entry binding must not start a confirmation."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_DISCOVERY},
        data={"vehicle_id": "789", "vehicle_name": "New Vehicle", CONF_API_KEY: "old_key"},
    )

    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "entry_not_found"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_reauth_confirm_reloads_loaded_entry_once(
    hass: HomeAssistant,
    mock_autopi_client,
    mock_vehicle,
    mock_api_vehicle_response,
):
    """Confirming reauth on a loaded entry reloads once without a second listener reload."""
    mock_autopi_client.get_vehicles.return_value = [mock_vehicle]
    mock_autopi_client.get_trips.return_value = (0, [])
    mock_autopi_client.get_trips_page = AsyncMock(return_value={"count": 0, "results": []})

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AutoPi",
        data={
            CONF_API_KEY: "old_api_key",
            CONF_BASE_URL: DEFAULT_BASE_URL,
            CONF_SELECTED_VEHICLES: ["123"],
        },
        minor_version=2,
    )
    entry.add_to_hass(hass)

    with (
        patch("custom_components.autopi.coordinator.AutoPiClient", return_value=mock_autopi_client),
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

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"

        with patch.object(
            hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
        ) as mock_reload:
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], user_input={CONF_API_KEY: "new_valid_key"}
            )
            await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "new_valid_key"
    mock_reload.assert_awaited_once_with(entry.entry_id)
    assert not hass.data.get(RELOAD_SUPPRESS_LISTENER_KEY)


class TestFlowTranslations:
    """Verify config/options flow error keys and recovery guidance across translations."""

    def test_error_keys_and_recovery_guidance_match(self):
        """Both strings.json and translations/en.json define consistent errors with guidance."""
        integration_dir = Path(__file__).resolve().parents[1] / "custom_components" / "autopi"
        strings = json.loads((integration_dir / "strings.json").read_text())
        en_translations = json.loads((integration_dir / "translations" / "en.json").read_text())

        shared_error_keys = {
            "cannot_connect",
            "invalid_auth",
            "invalid_base_url",
            "insufficient_permissions",
            "rate_limited",
            "service_unavailable",
            "unknown",
        }
        expected_config_errors = shared_error_keys | {"no_vehicles"}

        for payload in (strings, en_translations):
            assert set(payload["config"]["error"]) == expected_config_errors
            assert set(payload["options"]["error"]) == shared_error_keys

            for msg in payload["config"]["error"].values():
                assert ". " in msg
            for msg in payload["options"]["error"].values():
                assert ". " in msg
            assert ". " in payload["config"]["abort"]["no_vehicles"]

        assert strings["config"]["error"] == en_translations["config"]["error"]
        assert strings["options"]["error"] == en_translations["options"]["error"]
        assert strings["config"]["abort"] == en_translations["config"]["abort"]
        assert strings["options"]["abort"] == en_translations["options"]["abort"]

    def test_setup_vehicle_field_has_guidance(self):
        """Initial vehicle selection exposes a field hint in both translation sources."""
        integration_dir = Path(__file__).resolve().parents[1] / "custom_components" / "autopi"
        for filename in ("strings.json", "translations/en.json"):
            payload = json.loads((integration_dir / filename).read_text())
            step = payload["config"]["step"]["select_vehicles"]
            assert step.get("data_description", {}).get(CONF_SELECTED_VEHICLES), (
                "Missing setup vehicle field hint"
            )

    async def test_setup_base_url_hint_uses_description_placeholder(self, hass: HomeAssistant):
        """Both setup hints can render the default endpoint without a literal URL."""
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["step_id"] == "user"
        placeholders = result["description_placeholders"]
        integration_dir = Path(__file__).resolve().parents[1] / "custom_components" / "autopi"
        for filename in ("strings.json", "translations/en.json"):
            payload = json.loads((integration_dir / filename).read_text())
            hint = payload["config"]["step"]["user"]["data_description"][CONF_BASE_URL]
            assert "://" not in hint, "Supply the setup URL via a description placeholder"
            assert "HTTPS" in hint
            assert placeholders is not None
            assert "https://api.autopi.io" in hint.format_map(placeholders)

    def test_step_and_entity_translation_parity(self):
        """strings.json and translations/en.json stay in parity for steps and event entities."""
        integration_dir = Path(__file__).resolve().parents[1] / "custom_components" / "autopi"
        strings = json.loads((integration_dir / "strings.json").read_text())
        en_translations = json.loads((integration_dir / "translations" / "en.json").read_text())

        assert strings == en_translations
        assert {
            "user",
            "select_vehicles",
            "reauth_confirm",
            "discovery_confirm",
        } <= set(en_translations["config"]["step"])
        assert "{vehicle}" in en_translations["config"]["step"]["discovery_confirm"]["description"]
        assert {"init", "api_key", "select_vehicles"} <= set(en_translations["options"]["step"])
        assert {
            "vehicle_events",
            "simplified_events",
            "dtc_events",
            "rfid_events",
        } <= set(en_translations["entity"]["event"])
