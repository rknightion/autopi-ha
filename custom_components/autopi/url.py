"""Base URL validation helpers for the AutoPi integration."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

from .exceptions import AutoPiInvalidBaseURLError

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

_DISALLOWED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".home.arpa",
    ".lan",
    ".home",
)


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is not globally routable."""
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None and _is_disallowed_ip(ip.ipv4_mapped):
            return True
        if ip.sixtofour is not None and _is_disallowed_ip(ip.sixtofour):
            return True
        if ip.teredo is not None and any(_is_disallowed_ip(addr) for addr in ip.teredo):
            return True

    return False


def _validate_and_normalize_host(hostname: str) -> str:
    """Validate and normalize a destination hostname or public IP literal."""
    if not hostname or hostname.endswith(".."):
        raise AutoPiInvalidBaseURLError("API base URL must include a valid host")

    host_no_dot = hostname.rstrip(".")
    if not host_no_dot:
        raise AutoPiInvalidBaseURLError("API base URL must include a valid host")

    try:
        ip = ipaddress.ip_address(host_no_dot)
    except ValueError:
        ip = None

    if ip is not None:
        if _is_disallowed_ip(ip):
            raise AutoPiInvalidBaseURLError("API base URL must target a public host")
        if isinstance(ip, ipaddress.IPv6Address):
            return f"[{ip.compressed}]"
        return ip.compressed

    if any(ch in host_no_dot for ch in (":", "[", "]")):
        raise AutoPiInvalidBaseURLError("API base URL contains an invalid host")

    try:
        ascii_host = host_no_dot.encode("idna").decode("ascii").lower()
    except UnicodeError as err:
        raise AutoPiInvalidBaseURLError("API base URL contains an invalid hostname") from err

    if len(ascii_host) > 253 or "." not in ascii_host:
        raise AutoPiInvalidBaseURLError("API base URL must use a fully qualified public hostname")

    if ascii_host == "localhost" or ascii_host.endswith(_DISALLOWED_HOST_SUFFIXES):
        raise AutoPiInvalidBaseURLError("API base URL must target a public host")

    labels = ascii_host.split(".")
    if any(not _LABEL_RE.match(label) for label in labels):
        raise AutoPiInvalidBaseURLError("API base URL contains an invalid hostname")

    tld = labels[-1]
    is_valid_tld = (len(tld) >= 2 and tld.isalpha()) or (tld.startswith("xn--") and len(tld) > 4)
    if not is_valid_tld:
        raise AutoPiInvalidBaseURLError("API base URL must use a valid public hostname")

    return ascii_host


def validate_base_url(base_url: str) -> str:
    """Validate and normalize an AutoPi API base URL.

    Requires an HTTPS URL targeting a public hostname or public IP literal,
    with no embedded credentials, query string, fragment, or relative path
    traversal segments.

    Args:
        base_url: Configured API base URL string.

    Returns:
        Normalized HTTPS base URL without a trailing slash.

    Raises:
        AutoPiInvalidBaseURLError: If the base URL does not satisfy the policy.
    """
    if not isinstance(base_url, str):
        raise AutoPiInvalidBaseURLError("API base URL must be a string")

    cleaned = base_url.strip()
    if not cleaned:
        raise AutoPiInvalidBaseURLError("API base URL must not be empty")

    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        raise AutoPiInvalidBaseURLError("API base URL must not contain whitespace or control chars")

    if "\\" in cleaned or "?" in cleaned or "#" in cleaned:
        raise AutoPiInvalidBaseURLError(
            "API base URL must not contain backslashes, queries, or fragments"
        )

    try:
        parsed = urlsplit(cleaned)
        username = parsed.username
        password = parsed.password
        port = parsed.port
        hostname = parsed.hostname
    except ValueError as err:
        raise AutoPiInvalidBaseURLError("API base URL is malformed") from err

    if parsed.scheme != "https":
        raise AutoPiInvalidBaseURLError("API base URL must use the https scheme")

    if username is not None or password is not None or "@" in parsed.netloc:
        raise AutoPiInvalidBaseURLError("API base URL must not include embedded credentials")

    if "%" in parsed.netloc or parsed.netloc.endswith(":"):
        raise AutoPiInvalidBaseURLError("API base URL contains an invalid authority")

    if port is not None and not 1 <= port <= 65535:
        raise AutoPiInvalidBaseURLError("API base URL port must be between 1 and 65535")

    if hostname is None:
        raise AutoPiInvalidBaseURLError("API base URL must include a host")

    normalized_host = _validate_and_normalize_host(hostname)

    path = parsed.path.rstrip("/")
    if path:
        if ";" in path or "//" in path:
            raise AutoPiInvalidBaseURLError("API base URL contains an invalid path")
        if any(segment in {".", ".."} for segment in path.split("/")):
            raise AutoPiInvalidBaseURLError("API base URL path must not contain dot segments")

    port_suffix = f":{port}" if port is not None else ""
    return f"https://{normalized_host}{port_suffix}{path}"
