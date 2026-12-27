"""Tests for API base URL validation, redirect policy, and error-body logging."""

from __future__ import annotations

import ipaddress
import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.autopi.client import AutoPiClient
from custom_components.autopi.config_flow import AutoPiConfigFlow
from custom_components.autopi.const import (
    CONF_API_KEY,
    CONF_BASE_URL,
    DEFAULT_BASE_URL,
    DEFAULT_UPDATE_INTERVAL_FAST_MINUTES,
    DOMAIN,
)
from custom_components.autopi.exceptions import (
    AutoPiAPIError,
    AutoPiError,
    AutoPiInvalidBaseURLError,
)
from custom_components.autopi.url import validate_base_url

from .conftest import create_mock_aiohttp_response

INTEGRATION_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "autopi"


def _async_cm(return_value: Mock) -> AsyncMock:
    cm = AsyncMock()
    cm.__aenter__.return_value = return_value
    cm.__aexit__.return_value = None
    return cm


@pytest.fixture
def mock_session() -> Mock:
    """Create a mock aiohttp ClientSession."""
    session = Mock(spec=aiohttp.ClientSession)
    session.close = AsyncMock()
    session.request = Mock()
    return session


VALID_BASE_URLS = [
    ("https://api.autopi.io", "https://api.autopi.io"),
    ("https://api.autopi.io/", "https://api.autopi.io"),
    ("https://api.autopi.example", "https://api.autopi.example"),
    ("https://api.autopi.example:8443/v1/", "https://api.autopi.example:8443/v1"),
    ("HTTPS://API.AUTOPI.EXAMPLE/", "https://api.autopi.example"),
    ("  https://api.autopi.example/custom  ", "https://api.autopi.example/custom"),
]

INVALID_BASE_URLS = [
    pytest.param("http://api.autopi.io", id="http-scheme"),
    pytest.param("ftp://api.autopi.example", id="ftp-scheme"),
    pytest.param("file:///etc/hosts", id="file-scheme"),
    pytest.param("api.autopi.io", id="missing-scheme"),
    pytest.param("", id="empty"),
    pytest.param("   ", id="whitespace"),
    pytest.param("https://", id="missing-host"),
    pytest.param("https:///vehicle/v2/profile", id="empty-host-with-path"),
    pytest.param(
        "https://" + "account" + ":" + "value" + "@api.autopi.example",
        id="embedded-credentials",
    ),
    pytest.param("https://user@api.autopi.example", id="embedded-username"),
    pytest.param("https://api.autopi.example?foo=bar", id="query-string"),
    pytest.param("https://api.autopi.example?", id="empty-query"),
    pytest.param("https://api.autopi.example#section", id="fragment"),
    pytest.param("https://api.autopi.example#", id="empty-fragment"),
    pytest.param("https://api.autopi.example\\path", id="backslash"),
    pytest.param("https://api.autopi.example/v1/../v2", id="dot-dot-segment"),
    pytest.param("https://api.autopi.example/./v1", id="dot-segment"),
    pytest.param("https://api.autopi.example/v1;param=1", id="path-params"),
    pytest.param("https://api.autopi.example:99999", id="port-out-of-range"),
    pytest.param("https://api.autopi.example:0", id="port-zero"),
    pytest.param("https://api.autopi.example:", id="empty-port"),
    pytest.param("https://[::1", id="unclosed-ipv6-bracket"),
    pytest.param("https://[not-an-ip]", id="bracketed-non-ip"),
    pytest.param("https://::1]", id="unopened-ipv6-bracket"),
    pytest.param("https://[::1]foo", id="trailing-ipv6-host-garbage"),
    pytest.param("https://api.autopi.example/v1\r\nX-Test: 1", id="control-chars"),
    pytest.param("https://localhost", id="localhost"),
    pytest.param("https://api.localhost", id="localhost-subdomain"),
    pytest.param("https://autopi.local", id="dot-local"),
    pytest.param("https://autopi.local.", id="dot-local-trailing-dot"),
    pytest.param("https://service.internal", id="dot-internal"),
    pytest.param("https://box.localdomain", id="dot-localdomain"),
    pytest.param("https://router.home.arpa", id="home-arpa"),
    pytest.param("https://intranet", id="single-label-host"),
    pytest.param("https://127.0.0.1", id="ipv4-loopback"),
    pytest.param("https://[::1]", id="ipv6-loopback"),
    pytest.param(f"https://{ipaddress.IPv4Address(0x0A000001)}", id="ipv4-private-10"),
    pytest.param(f"https://{ipaddress.IPv4Address(0xAC100001)}", id="ipv4-private-172"),
    pytest.param(f"https://{ipaddress.IPv4Address(0xC0A80101)}", id="ipv4-private-192"),
    pytest.param("https://169.254.169.254", id="ipv4-link-local"),
    pytest.param("https://100.64.0.1", id="ipv4-cgnat"),
    pytest.param("https://0.0.0.0", id="ipv4-unspecified"),
    pytest.param("https://224.0.0.1", id="ipv4-multicast"),
    pytest.param("https://[::]", id="ipv6-unspecified"),
    pytest.param("https://[fe80::1]", id="ipv6-link-local"),
    pytest.param("https://[fc00::1]", id="ipv6-ula-fc"),
    pytest.param("https://[fd12::1]", id="ipv6-ula-fd"),
    pytest.param("https://[ff02::1]", id="ipv6-multicast"),
    pytest.param("https://[::ffff:127.0.0.1]", id="ipv4-mapped-loopback"),
    pytest.param("https://[::ffff:169.254.169.254]", id="ipv4-mapped-link-local"),
    pytest.param("https://[2002:7f00:0001::1]", id="ipv6-6to4-loopback"),
    pytest.param("https://[64:ff9b::127.0.0.1]", id="ipv6-nat64-loopback"),
    pytest.param("https://2130706433", id="ipv4-decimal-integer"),
    pytest.param("https://0177.0.0.1", id="ipv4-octal"),
    pytest.param("https://127.1", id="ipv4-shorthand"),
    pytest.param("https://0x7f.0.0.1", id="ipv4-hex"),
]


@pytest.mark.parametrize(("raw_url", "expected"), VALID_BASE_URLS)
def test_client_accepts_valid_https_base_urls(
    mock_session: Mock, raw_url: str, expected: str
) -> None:
    """AutoPiClient accepts and normalizes valid public HTTPS base URLs."""
    client = AutoPiClient(mock_session, "test_api_key", raw_url)
    assert client._base_url == expected


@pytest.mark.parametrize(
    "malformed_url",
    [
        "https://[::1",
        "https://[not-an-ip]",
        "https://::1]",
        "https://[::1]foo",
    ],
)
def test_validate_base_url_translates_parse_errors(malformed_url: str) -> None:
    """validate_base_url translates URL parsing failures into AutoPiInvalidBaseURLError."""
    with pytest.raises(AutoPiInvalidBaseURLError):
        validate_base_url(malformed_url)


@pytest.mark.parametrize("invalid_url", INVALID_BASE_URLS)
def test_client_rejects_invalid_base_url_at_init(mock_session: Mock, invalid_url: str) -> None:
    """AutoPiClient rejects invalid or non-public base URLs during initialization."""
    with pytest.raises(AutoPiError):
        AutoPiClient(mock_session, "test_api_key", invalid_url)

    mock_session.request.assert_not_called()


async def test_client_rejects_invalid_base_url_at_request_time(mock_session: Mock) -> None:
    """AutoPiClient validates base_url again before dispatching a request."""
    client = AutoPiClient(mock_session, "test_api_key", DEFAULT_BASE_URL)
    client._base_url = "http://api.autopi.example"

    with pytest.raises(AutoPiError):
        await client.get_vehicles()

    mock_session.request.assert_not_called()


@pytest.mark.parametrize("status_code", [301, 302, 307, 308])
async def test_client_disables_redirects_and_rejects_3xx(
    mock_session: Mock, status_code: int
) -> None:
    """AutoPiClient disables automatic redirects and raises cleanly on 3xx responses."""
    client = AutoPiClient(mock_session, "test_api_key", DEFAULT_BASE_URL)
    mock_response = Mock()
    mock_response.status = status_code
    mock_response.text = AsyncMock(return_value="Moved")
    mock_response.json = AsyncMock(side_effect=AssertionError("Must not parse JSON on redirect"))
    mock_session.request.return_value = _async_cm(mock_response)

    with pytest.raises(AutoPiAPIError) as exc_info:
        await client.get_vehicles()

    assert exc_info.value.status_code == status_code
    mock_session.request.assert_called_once()
    assert mock_session.request.call_args.kwargs.get("allow_redirects") is False


async def test_config_flow_accepts_custom_https_base_url(
    hass: HomeAssistant, mock_api_vehicle_response: dict[str, object]
) -> None:
    """Config flow preserves supported custom HTTPS endpoints and disables redirects."""
    flow = AutoPiConfigFlow()
    flow.hass = hass

    with patch(
        "custom_components.autopi.config_flow.async_get_clientsession"
    ) as mock_session_getter:
        mock_session = AsyncMock()
        mock_response = create_mock_aiohttp_response(200, mock_api_vehicle_response)
        mock_session.get = Mock(return_value=mock_response)
        mock_session_getter.return_value = mock_session

        result = await flow.async_step_user(
            {
                CONF_API_KEY: "test_api_key",
                CONF_BASE_URL: "https://api.autopi.example/",
            }
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "select_vehicles"
    assert flow._base_url == "https://api.autopi.example"
    mock_session.get.assert_called_once()
    assert mock_session.get.call_args.kwargs.get("allow_redirects") is False


@pytest.mark.parametrize(
    "invalid_url",
    [
        "http://api.autopi.io",
        "https://localhost",
        "https://127.0.0.1",
        "https://169.254.169.254",
        "https://autopi.local",
        "https://" + "account" + ":" + "value" + "@api.autopi.example",
        "https://[::1",
        "https://[not-an-ip]",
    ],
)
async def test_config_flow_user_rejects_invalid_base_url(
    hass: HomeAssistant, invalid_url: str
) -> None:
    """Config flow rejects invalid base URLs without making an HTTP request."""
    flow = AutoPiConfigFlow()
    flow.hass = hass

    with patch(
        "custom_components.autopi.config_flow.async_get_clientsession"
    ) as mock_session_getter:
        mock_session = AsyncMock()
        mock_session.get = Mock()
        mock_session_getter.return_value = mock_session

        result = await flow.async_step_user(
            {
                CONF_API_KEY: "test_api_key",
                CONF_BASE_URL: invalid_url,
            }
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_BASE_URL: "invalid_base_url"}
    mock_session.get.assert_not_called()


async def test_config_flow_user_rejects_redirect(hass: HomeAssistant) -> None:
    """Config flow refuses redirect responses and reports cannot_connect."""
    flow = AutoPiConfigFlow()
    flow.hass = hass

    with patch(
        "custom_components.autopi.config_flow.async_get_clientsession"
    ) as mock_session_getter:
        mock_session = AsyncMock()
        mock_response = create_mock_aiohttp_response(302, text="Found")
        mock_session.get = Mock(return_value=mock_response)
        mock_session_getter.return_value = mock_session

        result = await flow.async_step_user(
            {
                CONF_API_KEY: "test_api_key",
                CONF_BASE_URL: DEFAULT_BASE_URL,
            }
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}
    assert mock_session.get.call_args.kwargs.get("allow_redirects") is False


async def test_config_flow_reauth_rejects_invalid_stored_base_url(hass: HomeAssistant) -> None:
    """Reauth flow validates the existing entry base_url before sending credentials."""
    entry = config_entries.ConfigEntry(
        version=1,
        minor_version=2,
        domain=DOMAIN,
        title="AutoPi",
        data={
            CONF_API_KEY: "old_key",
            CONF_BASE_URL: "http://api.autopi.io",
        },
        source=config_entries.SOURCE_USER,
        entry_id="test_reauth_entry",
        discovery_keys={},
        options={},
        subentries_data={},
        unique_id="test_reauth_unique",
    )
    hass.config_entries._entries[entry.entry_id] = entry

    flow = AutoPiConfigFlow()
    flow.hass = hass
    flow.context = {"entry_id": entry.entry_id}

    with patch(
        "custom_components.autopi.config_flow.async_get_clientsession"
    ) as mock_session_getter:
        mock_session = AsyncMock()
        mock_session.get = Mock()
        mock_session_getter.return_value = mock_session

        result = await flow.async_step_reauth_confirm({CONF_API_KEY: "new_key"})

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_base_url"}
    mock_session.get.assert_not_called()


async def test_options_flow_api_key_rejects_invalid_stored_base_url(
    hass: HomeAssistant, mock_config_entry_options: dict[str, object]
) -> None:
    """Options flow validates the stored base_url before sending a new API key."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AutoPi",
        data={
            CONF_API_KEY: "old_key",
            CONF_BASE_URL: "http://api.autopi.io",
        },
        options=mock_config_entry_options,
        entry_id="test_options_entry",
        unique_id="test_options_unique",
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
        mock_session.get = Mock()
        mock_session_getter.return_value = mock_session

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={CONF_API_KEY: "new_key"},
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "api_key"
    assert result["errors"] == {"base": "invalid_base_url"}
    mock_session.get.assert_not_called()


async def test_options_flow_api_key_disables_redirects(
    hass: HomeAssistant, mock_config_entry_options: dict[str, object]
) -> None:
    """Options flow disables automatic redirects when validating a new API key."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AutoPi",
        data={
            CONF_API_KEY: "old_key",
            CONF_BASE_URL: DEFAULT_BASE_URL,
        },
        options=mock_config_entry_options,
        entry_id="test_options_redirect",
        unique_id="test_options_redirect_unique",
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
        mock_response = create_mock_aiohttp_response(302, text="Found")
        mock_session.get = Mock(return_value=mock_response)
        mock_session_getter.return_value = mock_session

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={CONF_API_KEY: "new_key"},
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "api_key"
    assert result["errors"] == {"base": "cannot_connect"}
    assert mock_session.get.call_args.kwargs.get("allow_redirects") is False


async def test_config_flow_error_logging_omits_raw_response_body(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Config flow logs status code without raw HTTP error response body or API key."""
    caplog.set_level(logging.DEBUG, logger="custom_components.autopi.config_flow")
    sentinel_body = "sentinel-raw-error-payload-text"
    sentinel_key = "sentinel-api-token-value"

    flow = AutoPiConfigFlow()
    flow.hass = hass

    with patch(
        "custom_components.autopi.config_flow.async_get_clientsession"
    ) as mock_session_getter:
        mock_session = AsyncMock()
        mock_response = create_mock_aiohttp_response(500, text=sentinel_body)
        mock_session.get = Mock(return_value=mock_response)
        mock_session_getter.return_value = mock_session

        result = await flow.async_step_user(
            {
                CONF_API_KEY: sentinel_key,
                CONF_BASE_URL: DEFAULT_BASE_URL,
            }
        )

    assert result["errors"] == {"base": "service_unavailable"}
    assert "500" in caplog.text
    assert sentinel_body not in caplog.text
    assert sentinel_key not in caplog.text


@pytest.mark.parametrize("status_code", [302, 400, 500])
async def test_client_error_logging_omits_raw_response_body_and_auth(
    mock_session: Mock, caplog: pytest.LogCaptureFixture, status_code: int
) -> None:
    """AutoPiClient never logs raw error payloads or API keys and keeps raw bodies out of errors."""
    caplog.set_level(logging.DEBUG, logger="custom_components.autopi.client")
    sentinel_body = "sentinel-client-error-payload-text"
    sentinel_key = "sentinel-client-token-value"

    client = AutoPiClient(mock_session, sentinel_key, DEFAULT_BASE_URL)
    mock_response = Mock()
    mock_response.status = status_code
    mock_response.text = AsyncMock(return_value=sentinel_body)
    mock_response.json = AsyncMock(side_effect=ValueError("invalid json"))
    mock_session.request.return_value = _async_cm(mock_response)

    with (
        patch("custom_components.autopi.client.asyncio.sleep", AsyncMock()),
        pytest.raises(AutoPiAPIError) as exc_info,
    ):
        await client.get_vehicles()

    assert str(status_code) in caplog.text
    assert sentinel_body not in caplog.text
    assert sentinel_key not in caplog.text
    assert sentinel_body not in str(exc_info.value)
    assert sentinel_body not in repr(exc_info.value.data)


def test_invalid_base_url_translations_exist() -> None:
    """Both strings.json and translations/en.json define the invalid_base_url error key."""
    for relative in ("strings.json", "translations/en.json"):
        data = json.loads((INTEGRATION_DIR / relative).read_text(encoding="utf-8"))
        assert data["config"]["error"]["invalid_base_url"]
        assert data["options"]["error"]["invalid_base_url"]
