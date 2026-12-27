"""Config flow for AutoPi integration."""

from __future__ import annotations

import logging
from collections.abc import Iterable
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
from homeassistant.config_entries import ConfigEntryState, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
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
    RELOAD_SUPPRESS_LISTENER_KEY,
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
from .types import AutoPiRuntimeData, AutoPiVehicle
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


def _normalize_base_url(base_url: str | None) -> str:
    """Normalize an AutoPi API base URL for comparison and storage."""
    return (base_url or DEFAULT_BASE_URL).strip().rstrip("/") or DEFAULT_BASE_URL


def _build_vehicle_options(
    vehicles: list[AutoPiVehicle],
    extra_selected_ids: Iterable[str] = (),
) -> dict[str, str]:
    """Build display labels keyed by vehicle ID for multi-select forms."""
    options = {
        str(vehicle.id): f"{vehicle.name} ({vehicle.license_plate})"
        if vehicle.license_plate
        else vehicle.name
        for vehicle in vehicles
    }
    for vehicle_id in extra_selected_ids:
        options.setdefault(str(vehicle_id), f"Vehicle {vehicle_id}")
    return options


def _build_vehicle_selection_schema(
    vehicle_options: dict[str, str],
    defaults: list[str],
) -> vol.Schema:
    """Build the multi-select vehicle selection schema."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_SELECTED_VEHICLES,
                default=defaults,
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
    )


def _registered_vehicle_ids(hass: HomeAssistant, entry_id: str) -> set[str]:
    """Return vehicle IDs currently registered as devices for a config entry."""
    device_registry = dr.async_get(hass)
    return {
        identifier.removeprefix("vehicle_")
        for device in dr.async_entries_for_config_entry(device_registry, entry_id)
        for domain, identifier in device.identifiers
        if domain == DOMAIN and identifier.startswith("vehicle_")
    }


def _initialized_vehicle_ids(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> set[str]:
    """Return vehicle IDs initialized by the loaded entry's platforms."""
    runtime_data = getattr(entry, "runtime_data", None)
    if isinstance(runtime_data, AutoPiRuntimeData):
        if runtime_data.initialized_vehicle_ids is not None:
            return {str(vehicle_id) for vehicle_id in runtime_data.initialized_vehicle_ids}
        if isinstance(runtime_data.coordinator.data, dict):
            return {str(vehicle_id) for vehicle_id in runtime_data.coordinator.data}
    return _registered_vehicle_ids(hass, entry.entry_id)


async def _async_apply_entry_update(
    hass: HomeAssistant,
    entry: config_entries.ConfigEntry,
    *,
    data: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    reload_entry: bool,
) -> None:
    """Persist updated entry data/options and reload once when requested."""

    def _update_entry() -> bool:
        if data is not None and options is not None:
            return hass.config_entries.async_update_entry(entry, data=data, options=options)
        if data is not None:
            return hass.config_entries.async_update_entry(entry, data=data)
        if options is not None:
            return hass.config_entries.async_update_entry(entry, options=options)
        return False

    if reload_entry and entry.state is ConfigEntryState.LOADED:
        suppressed = hass.data.setdefault(RELOAD_SUPPRESS_LISTENER_KEY, set())
        suppressed.add(entry.entry_id)
        changed = _update_entry()
        if not changed:
            suppressed.discard(entry.entry_id)
        await hass.config_entries.async_reload(entry.entry_id)
        return

    _update_entry()
    if reload_entry:
        await hass.config_entries.async_reload(entry.entry_id)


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

    def _is_duplicate_entry(self, api_key: str, base_url: str) -> bool:
        """Return True if an existing config entry uses the same credentials and base URL."""
        normalized_url = _normalize_base_url(base_url)
        return any(
            entry.data.get(CONF_API_KEY) == api_key
            and _normalize_base_url(entry.data.get(CONF_BASE_URL)) == normalized_url
            for entry in self._async_current_entries()
        )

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
                if self._is_duplicate_entry(self._api_key, self._base_url):
                    return self.async_abort(reason="already_configured")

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
            if self._is_duplicate_entry(self._api_key or "", self._base_url):
                return self.async_abort(reason="already_configured")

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
        vehicle_options = _build_vehicle_options(self._vehicles)

        # Show vehicle selection form
        return self.async_show_form(
            step_id="select_vehicles",
            data_schema=_build_vehicle_selection_schema(
                vehicle_options, list(vehicle_options.keys())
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

                    await _async_apply_entry_update(
                        self.hass,
                        existing_entry,
                        data={
                            **existing_entry.data,
                            CONF_SELECTED_VEHICLES: selected_vehicles,
                        },
                        reload_entry=True,
                    )

                    _LOGGER.debug("Added vehicle %s to existing AutoPi config entry", vehicle_id)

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
                        await _async_apply_entry_update(
                            self.hass,
                            existing_entry,
                            data={
                                **existing_entry.data,
                                CONF_API_KEY: self._api_key,
                            },
                            reload_entry=True,
                        )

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

    def __init__(self) -> None:
        """Initialize the options flow."""
        super().__init__()
        self._pending_options: dict[str, Any] = {}
        self._pending_api_key: str | None = None
        self._wants_api_key = False
        self._wants_vehicles = False
        self._vehicles: list[AutoPiVehicle] = []

    def _extract_options(self, user_input: dict[str, Any]) -> dict[str, Any]:
        """Build updated options mapping from init step submission."""
        options_data = dict(self.config_entry.options)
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
        return options_data

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self._pending_options = self._extract_options(user_input)
            self._wants_api_key = bool(user_input.get("update_api_key"))
            self._wants_vehicles = bool(user_input.get("update_vehicles"))

            if self._wants_api_key:
                return await self.async_step_api_key()

            if self._wants_vehicles:
                api_key = self.config_entry.data[CONF_API_KEY]
                base_url = _normalize_base_url(self.config_entry.data.get(CONF_BASE_URL))
                try:
                    self._vehicles = await _validate_api_connection(
                        self.hass,
                        api_key,
                        base_url,
                        parse_vehicles=True,
                    )
                except AutoPiError as err:
                    errors["base"] = _map_api_error(err, context="vehicle list fetch")
                except Exception:  # pylint: disable=broad-except
                    _LOGGER.exception("Unexpected error during vehicle list fetch")
                    errors["base"] = "unknown"
                else:
                    return await self.async_step_select_vehicles()
            else:
                _LOGGER.debug("Updating options with: %s", user_input)
                return self.async_create_entry(title="", data=self._pending_options)

        # Get current values from pending edits, options, or defaults
        source_options = self._pending_options or self.config_entry.options
        current_fast = source_options.get(
            CONF_UPDATE_INTERVAL_FAST, DEFAULT_UPDATE_INTERVAL_FAST_MINUTES
        )
        current_auto_zero = source_options.get(CONF_AUTO_ZERO_ENABLED, False)
        current_discovery = source_options.get(CONF_DISCOVERY_ENABLED, True)
        current_suppress_accel = source_options.get(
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
                    vol.Optional("update_api_key", default=self._wants_api_key): bool,
                    vol.Optional("update_vehicles", default=self._wants_vehicles): bool,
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
            errors=errors,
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
            base_url = _normalize_base_url(self.config_entry.data.get(CONF_BASE_URL))

            try:
                vehicles = await _validate_api_connection(
                    self.hass,
                    api_key,
                    base_url,
                    parse_vehicles=self._wants_vehicles,
                )
            except AutoPiError as err:
                errors["base"] = _map_api_error(err, context="API key validation")
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during API key validation")
                errors["base"] = "unknown"
            else:
                if self._wants_vehicles:
                    self._pending_api_key = api_key
                    self._vehicles = vehicles
                    return await self.async_step_select_vehicles()

                new_data = {
                    **self.config_entry.data,
                    CONF_API_KEY: api_key,
                }
                new_options = {
                    **self.config_entry.options,
                    **self._pending_options,
                }
                await _async_apply_entry_update(
                    self.hass,
                    self.config_entry,
                    data=new_data,
                    options=new_options,
                    reload_entry=True,
                )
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

    async def async_step_select_vehicles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle in-place vehicle selection updates in options flow."""
        existing_selected = self.config_entry.data.get(CONF_SELECTED_VEHICLES)
        all_api_ids = [str(vehicle.id) for vehicle in self._vehicles]
        default_selected = (
            list(all_api_ids)
            if existing_selected is None
            else [str(vehicle_id) for vehicle_id in existing_selected]
        )

        if user_input is not None:
            selected = list(
                dict.fromkeys(
                    str(vehicle_id) for vehicle_id in user_input.get(CONF_SELECTED_VEHICLES, [])
                )
            )
            new_data = {**self.config_entry.data}
            if self._pending_api_key is not None:
                new_data[CONF_API_KEY] = self._pending_api_key

            if existing_selected is None and all_api_ids and set(selected) == set(all_api_ids):
                new_data.pop(CONF_SELECTED_VEHICLES, None)
            else:
                new_data[CONF_SELECTED_VEHICLES] = selected

            previous_ids = (
                set(all_api_ids) | _registered_vehicle_ids(self.hass, self.config_entry.entry_id)
                if existing_selected is None
                else {str(vehicle_id) for vehicle_id in existing_selected}
            )
            next_ids = (
                previous_ids
                if CONF_SELECTED_VEHICLES not in new_data
                else set(new_data[CONF_SELECTED_VEHICLES])
            )
            removed_ids = previous_ids - next_ids

            if removed_ids:
                device_registry = dr.async_get(self.hass)
                for vehicle_id in removed_ids:
                    device = device_registry.async_get_device_by_identifier(
                        (DOMAIN, f"vehicle_{vehicle_id}"),
                        self.config_entry.entry_id,
                    )
                    if device is not None:
                        device_registry.async_remove_device(device.id)

            if next_ids:
                discovery_unique_ids = {f"autopi_vehicle_{vid}" for vid in next_ids}
                for progress in self.hass.config_entries.flow.async_progress_by_handler(DOMAIN):
                    if progress.get("context", {}).get("unique_id") in discovery_unique_ids:
                        self.hass.config_entries.flow.async_abort(progress["flow_id"])

            new_options = {
                **self.config_entry.options,
                **self._pending_options,
            }
            is_loaded = self.config_entry.state is ConfigEntryState.LOADED
            has_uninitialized_selected = bool(
                is_loaded
                and (set(selected) - _initialized_vehicle_ids(self.hass, self.config_entry))
            )
            data_changed = new_data != dict(self.config_entry.data)
            if data_changed or has_uninitialized_selected:
                await _async_apply_entry_update(
                    self.hass,
                    self.config_entry,
                    data=new_data,
                    options=new_options,
                    reload_entry=is_loaded,
                )

            return self.async_create_entry(title="", data=new_options)

        vehicle_options = _build_vehicle_options(
            self._vehicles,
            extra_selected_ids=default_selected,
        )
        return self.async_show_form(
            step_id="select_vehicles",
            data_schema=_build_vehicle_selection_schema(vehicle_options, default_selected),
        )
