"""Config flow for AutoPi integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import aiohttp

if TYPE_CHECKING:
    # The locked Home Assistant version types its schemas using probatio.
    import probatio as vol
else:
    try:  # Home Assistant 2026.10+ validates with probatio, a voluptuous drop-in
        import probatio as vol
    except ImportError:  # pragma: no cover - older Home Assistant
        import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_API_KEY,
    CONF_AUTO_ZERO_ENABLED,
    CONF_BASE_URL,
    CONF_DISCOVERY_ENABLED,
    CONF_SCAN_INTERVAL,
    CONF_SELECTED_VEHICLES,
    CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
    CONF_UPDATE_INTERVAL_FAST,
    DEFAULT_BASE_URL,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DEFAULT_SUPPRESS_ACCEL_WHEN_STATIONARY,
    DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
    USER_AGENT,
    VEHICLE_PROFILE_ENDPOINT,
)
from .exceptions import (
    AutoPiAPIError,
    AutoPiAuthenticationError,
    AutoPiConnectionError,
    AutoPiError,
    AutoPiInvalidBaseURLError,
    AutoPiRateLimitError,
)
from .types import AutoPiVehicle
from .url import validate_base_url

_LOGGER = logging.getLogger(__name__)

_API_KEY_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)

# Configure third-party logging for config flow
loggers_to_configure = [
    "aiohttp",
]

for logger_name in loggers_to_configure:
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.ERROR)
    logger.propagate = False


async def _validate_api_connection(
    hass: HomeAssistant,
    api_key: str,
    base_url: str,
    *,
    parse_vehicles: bool = True,
) -> list[AutoPiVehicle]:
    """Validate an AutoPi API key and optionally return available vehicles."""
    validated_base_url = validate_base_url(base_url)
    session = async_get_clientsession(hass)

    headers = {
        "Authorization": f"APIToken {api_key}",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    url = f"{validated_base_url}{VEHICLE_PROFILE_ENDPOINT}"

    _LOGGER.debug("Testing API connection to %s", url)

    try:
        async with session.get(
            url,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=30),
            allow_redirects=False,
        ) as response:
            if response.status == 401:
                raise AutoPiAuthenticationError("Invalid API key")

            if response.status == 429:
                raise AutoPiRateLimitError(
                    "Rate limit exceeded",
                    status_code=response.status,
                )

            if 300 <= response.status < 400:
                _LOGGER.error("API returned unexpected redirect status %d", response.status)
                raise AutoPiConnectionError(f"API returned redirect status {response.status}")

            if response.status != 200:
                text = await response.text()
                _LOGGER.error(
                    "API returned status %d (%d characters)",
                    response.status,
                    len(text),
                )
                raise AutoPiAPIError(
                    f"API returned status {response.status}",
                    status_code=response.status,
                )

            if not parse_vehicles:
                return []

            data = await response.json()

            _LOGGER.debug(
                "Successfully connected to API, found %d vehicles",
                data.get("count", 0),
            )

            return [
                AutoPiVehicle.from_api_data(vehicle_data)
                for vehicle_data in data.get("results", [])
            ]

    except AutoPiError:
        raise
    except (aiohttp.ClientError, TimeoutError) as err:
        reason = type(err).__name__
        _LOGGER.error("Connection error during API test: %s", reason)
        raise AutoPiConnectionError(f"Failed to connect to AutoPi API: {reason}") from None
    except Exception:
        _LOGGER.exception("Unexpected error during API test")
        raise


def _map_api_error(err: AutoPiError, *, context: str) -> str:
    """Map a known AutoPi error to a config/options flow error key."""
    if isinstance(err, AutoPiInvalidBaseURLError):
        _LOGGER.warning("Rejected invalid API base URL during %s", context)
        return "invalid_base_url"
    if isinstance(err, AutoPiAuthenticationError):
        _LOGGER.warning("Authentication failed during %s", context)
        return "invalid_auth"
    if isinstance(err, AutoPiRateLimitError):
        _LOGGER.warning("AutoPi API rate limit exceeded during %s", context)
        return "rate_limited"
    if isinstance(err, AutoPiAPIError):
        if err.status_code == 403:
            _LOGGER.warning("Permission denied by AutoPi API during %s", context)
            return "insufficient_permissions"
        if err.status_code == 429:
            _LOGGER.warning("AutoPi API rate limit exceeded during %s", context)
            return "rate_limited"
        if err.status_code is not None and 500 <= err.status_code < 600:
            _LOGGER.warning(
                "AutoPi API server error (%d) during %s",
                err.status_code,
                context,
            )
            return "service_unavailable"
        _LOGGER.warning(
            "Unexpected AutoPi API status (%s) during %s",
            err.status_code,
            context,
        )
        return "unknown"
    if isinstance(err, AutoPiConnectionError):
        _LOGGER.warning("Failed to connect to AutoPi API during %s", context)
        return "cannot_connect"
    _LOGGER.warning("Unhandled AutoPi error during %s: %s", context, type(err).__name__)
    return "unknown"


class AutoPiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for AutoPi."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize the config flow."""
        super().__init__()
        self._api_key: str | None = None
        self._base_url: str = DEFAULT_BASE_URL
        self._vehicles: list[AutoPiVehicle] = []

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> OptionsFlow:
        """Get the options flow for this handler."""
        return AutoPiOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self._api_key = user_input[CONF_API_KEY]
            raw_base_url = user_input.get(CONF_BASE_URL, DEFAULT_BASE_URL)

            try:
                self._base_url = validate_base_url(raw_base_url)
            except AutoPiInvalidBaseURLError:
                _LOGGER.warning("Rejected invalid API base URL")
                errors[CONF_BASE_URL] = "invalid_base_url"
            else:
                _LOGGER.debug("Testing API connection with provided credentials")

                try:
                    # Test the API connection and get vehicles
                    vehicles = await self._test_api_connection()

                    if not vehicles:
                        _LOGGER.warning("No vehicles found in AutoPi account")
                        return self.async_abort(reason="no_vehicles")

                    self._vehicles = vehicles

                    # If we have vehicles, proceed to vehicle selection
                    return await self.async_step_select_vehicles()

                except AutoPiError as err:
                    errors["base"] = _map_api_error(err, context="API connection test")
                except Exception:  # pylint: disable=broad-except
                    _LOGGER.exception("Unexpected error during API connection test")
                    errors["base"] = "unknown"

        # Show the form
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): _API_KEY_SELECTOR,
                    vol.Optional(CONF_BASE_URL, default=DEFAULT_BASE_URL): str,
                }
            ),
            errors=errors,
        )

    async def async_step_select_vehicles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle vehicle selection step."""
        if user_input is not None:
            # Create the config entry
            selected_vehicles = user_input.get(CONF_SELECTED_VEHICLES, [])

            _LOGGER.debug(
                "Creating AutoPi config entry with %d selected vehicles",
                len(selected_vehicles),
            )

            data = {
                CONF_API_KEY: self._api_key,
                CONF_BASE_URL: self._base_url,
                CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL_MINUTES,
            }
            # No key means every vehicle. An empty list, which only the removal
            # of selected vehicles can leave behind, means none.
            if selected_vehicles:
                data[CONF_SELECTED_VEHICLES] = selected_vehicles

            return self.async_create_entry(title=DEFAULT_NAME, data=data)

        # Prepare vehicle options
        vehicle_options = {
            str(vehicle.id): f"{vehicle.name} ({vehicle.license_plate})"
            if vehicle.license_plate
            else vehicle.name
            for vehicle in self._vehicles
        }

        # Show vehicle selection form
        return self.async_show_form(
            step_id="select_vehicles",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SELECTED_VEHICLES,
                        default=list(vehicle_options.keys()),
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=k, label=v)
                                for k, v in vehicle_options.items()
                            ],
                            multiple=True,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    ),
                }
            ),
        )

    async def _test_api_connection(self) -> list[AutoPiVehicle]:
        """Test the API connection and return available vehicles.

        Returns:
            List of available vehicles

        Raises:
            AutoPiInvalidBaseURLError: If base URL is invalid
            AutoPiAuthenticationError: If authentication fails
            AutoPiRateLimitError: If API rate limit is exceeded
            AutoPiConnectionError: If connection fails
            AutoPiAPIError: If API returns an error
        """
        return await _validate_api_connection(
            self.hass,
            self._api_key or "",
            self._base_url,
        )

    async def async_step_discovery(self, discovery_info: dict[str, Any]) -> ConfigFlowResult:
        """Handle discovery of new vehicles.

        Args:
            discovery_info: Information about the discovered vehicle

        Returns:
            ConfigFlowResult
        """
        vehicle_id = discovery_info["vehicle_id"]
        vehicle_name = discovery_info["vehicle_name"]
        license_plate = discovery_info.get("license_plate", "")

        # Set unique ID to allow ignoring the discovery
        await self.async_set_unique_id(f"autopi_vehicle_{vehicle_id}")
        self._abort_if_unique_id_configured()

        # Store discovery info for later use
        self._discovered_vehicle = discovery_info

        # Create a user-friendly title
        title = f"{vehicle_name} ({license_plate})" if license_plate else vehicle_name

        _LOGGER.debug("Discovered new AutoPi vehicle: %s (ID: %s)", title, vehicle_id)

        # Set up the discovery confirmation
        self.context["title_placeholders"] = {
            "name": title,
        }

        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm discovery of new vehicle.

        Args:
            user_input: User input from form

        Returns:
            ConfigFlowResult
        """
        if user_input is not None:
            # User confirmed - add this vehicle to existing config entry
            vehicle_id = self._discovered_vehicle["vehicle_id"]

            # Find existing config entry with same API key
            existing_entry = None
            for entry in self._async_current_entries():
                if entry.data.get(CONF_API_KEY) == self._discovered_vehicle["api_key"]:
                    existing_entry = entry
                    break

            if existing_entry:
                selected_vehicles = existing_entry.data.get(CONF_SELECTED_VEHICLES)

                # With no selection the entry covers every vehicle. Adding an id would
                # narrow it to that one, so only reload it to create the entities.
                if selected_vehicles is None:
                    await self.hass.config_entries.async_reload(existing_entry.entry_id)
                elif vehicle_id not in selected_vehicles:
                    selected_vehicles = [*selected_vehicles, vehicle_id]

                    # Update config entry
                    self.hass.config_entries.async_update_entry(
                        existing_entry,
                        data={
                            **existing_entry.data,
                            CONF_SELECTED_VEHICLES: selected_vehicles,
                        },
                    )

                    _LOGGER.debug("Added vehicle %s to existing AutoPi config entry", vehicle_id)

                    # Reload the integration to pick up the new vehicle
                    await self.hass.config_entries.async_reload(existing_entry.entry_id)

                return self.async_abort(reason="vehicle_added")
            else:
                # No existing entry - create new one with just this vehicle
                base_url = validate_base_url(
                    self._discovered_vehicle.get("base_url", DEFAULT_BASE_URL)
                )
                return self.async_create_entry(
                    title=DEFAULT_NAME,
                    data={
                        CONF_API_KEY: self._discovered_vehicle["api_key"],
                        CONF_BASE_URL: base_url,
                        CONF_SELECTED_VEHICLES: [vehicle_id],
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL_MINUTES,
                    },
                )

        # Show confirmation form
        vehicle_name = self._discovered_vehicle["vehicle_name"]
        license_plate = self._discovered_vehicle.get("license_plate", "")

        description = f"{vehicle_name} ({license_plate})" if license_plate else vehicle_name

        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={
                "vehicle": description,
            },
        )

    async def async_step_reauth(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle reauthentication flow."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reauthentication confirmation step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Update the API key
            self._api_key = user_input[CONF_API_KEY]

            # Get the existing config entry
            existing_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
            if existing_entry:
                raw_base_url = existing_entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL)

                try:
                    self._base_url = validate_base_url(raw_base_url)
                    # Test the new API key
                    vehicles = await self._test_api_connection()

                    if vehicles:
                        # Update the config entry with the new API key
                        self.hass.config_entries.async_update_entry(
                            existing_entry,
                            data={
                                **existing_entry.data,
                                CONF_API_KEY: self._api_key,
                            },
                        )

                        await self.hass.config_entries.async_reload(existing_entry.entry_id)

                        return self.async_abort(reason="reauth_successful")
                    else:
                        errors["base"] = "no_vehicles"

                except AutoPiError as err:
                    errors["base"] = _map_api_error(err, context="reauthentication")
                except Exception:  # pylint: disable=broad-except
                    _LOGGER.exception("Unexpected error during reauthentication")
                    errors["base"] = "unknown"

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): _API_KEY_SELECTOR,
                }
            ),
            errors=errors,
        )


class AutoPiOptionsFlow(OptionsFlow):
    """Handle options flow for AutoPi."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            # Check if user wants to update API key
            if user_input.get("update_api_key"):
                return await self.async_step_api_key()

            # Otherwise save the update interval and auto-zero setting
            _LOGGER.debug("Updating options with: %s", user_input)

            # Map friendly names to internal config keys and remove update_api_key
            options_data = {}
            if "polling_interval" in user_input:
                options_data[CONF_UPDATE_INTERVAL_FAST] = user_input["polling_interval"]
            if "auto_zero_enabled" in user_input:
                options_data[CONF_AUTO_ZERO_ENABLED] = user_input["auto_zero_enabled"]
            if "discovery_enabled" in user_input:
                options_data[CONF_DISCOVERY_ENABLED] = user_input["discovery_enabled"]
            if "suppress_accel_when_stationary" in user_input:
                options_data[CONF_SUPPRESS_ACCEL_WHEN_STATIONARY] = user_input[
                    "suppress_accel_when_stationary"
                ]

            return self.async_create_entry(title="", data=options_data)

        # Get current interval from options or default
        current_fast = self.config_entry.options.get(
            CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
        )
        current_auto_zero = self.config_entry.options.get(CONF_AUTO_ZERO_ENABLED, False)
        current_discovery = self.config_entry.options.get(CONF_DISCOVERY_ENABLED, True)
        current_suppress_accel = self.config_entry.options.get(
            CONF_SUPPRESS_ACCEL_WHEN_STATIONARY,
            DEFAULT_SUPPRESS_ACCEL_WHEN_STATIONARY,
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "polling_interval",
                        default=current_fast,
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL_MINUTES,
                            max=MAX_SCAN_INTERVAL_MINUTES,
                            unit_of_measurement="minutes",
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional("update_api_key", default=False): bool,
                    vol.Optional(
                        "auto_zero_enabled",
                        default=current_auto_zero,
                    ): bool,
                    vol.Optional(
                        "suppress_accel_when_stationary",
                        default=current_suppress_accel,
                    ): bool,
                    vol.Optional(
                        "discovery_enabled",
                        default=current_discovery,
                    ): bool,
                }
            ),
            description_placeholders={
                "update_desc": "Update interval for all data",
            },
        )

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle API key update step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Test the new API key
            api_key = user_input[CONF_API_KEY]
            base_url = self.config_entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL)

            try:
                await _validate_api_connection(
                    self.hass,
                    api_key,
                    base_url,
                    parse_vehicles=False,
                )
            except AutoPiError as err:
                errors["base"] = _map_api_error(err, context="API key validation")
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during API key validation")
                errors["base"] = "unknown"
            else:
                # Valid API key - update the config entry
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={
                        **self.config_entry.data,
                        CONF_API_KEY: api_key,
                    },
                )

                # Reload the integration
                await self.hass.config_entries.async_reload(self.config_entry.entry_id)

                return self.async_abort(reason="api_key_updated")

        return self.async_show_form(
            step_id="api_key",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): _API_KEY_SELECTOR,
                }
            ),
            errors=errors,
        )
