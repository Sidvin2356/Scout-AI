"""SSRF-safe URL validation for external web fetching."""

from __future__ import annotations

import ipaddress
import socket
from typing import Callable, List, Optional
from urllib.parse import urlparse

_ALLOWED_SCHEMES = {"http", "https"}
_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata.internal"}


class UnsafeURLError(ValueError):
    """Raised when a URL fails scheme, hostname, or IP safety checks."""


def _is_forbidden_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_url(
    url: str,
    resolve_dns: bool = True,
    resolver: Optional[Callable[[str], List[str]]] = None,
) -> str:
    """Validate that a URL uses http/https and does not target internal/private networks."""
    if not url or not isinstance(url, str):
        raise UnsafeURLError("URL must be a non-empty string.")
    cleaned = url.strip()
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Disallowed URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Embedded URL credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise UnsafeURLError("URL must include a hostname.")
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise UnsafeURLError(f"Blocked internal hostname: {hostname!r}")

    # Direct IP literal check (parse inside try, raise UnsafeURLError outside)
    parsed_ip = None
    try:
        parsed_ip = ipaddress.ip_address(hostname)
    except ValueError:
        parsed_ip = None

    if parsed_ip is not None:
        if _is_forbidden_ip(hostname):
            raise UnsafeURLError(f"Blocked non-public IP literal: {hostname!r}")
        return cleaned

    if resolve_dns:
        ips: List[str]
        if resolver is not None:
            ips = resolver(hostname)
        else:
            try:
                infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
                ips = list({info[4][0] for info in infos if info[4]})
            except socket.gaierror as exc:
                raise UnsafeURLError(f"DNS resolution failed for {hostname!r}: {exc}") from exc

        if not ips:
            raise UnsafeURLError(f"No DNS records found for {hostname!r}")
        for ip in ips:
            if _is_forbidden_ip(ip):
                raise UnsafeURLError(f"Hostname {hostname!r} resolves to forbidden IP {ip!r}")

    return cleaned
