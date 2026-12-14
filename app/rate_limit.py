"""Client-IP resolution and privacy-preserving daily rate-limit keys."""

import hashlib
import hmac
import ipaddress
import os
from collections.abc import Sequence

from fastapi import Request


class RateLimitConfigurationError(RuntimeError):
    """Raised when the HMAC secret needed for persistent limiting is missing."""


def _trusted_proxy_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    configured = os.getenv("TRUSTED_PROXY_IPS", "")
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in configured.split(","):
        value = entry.strip()
        if not value:
            continue
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            # Invalid configuration must never cause an address to be trusted.
            continue
    return networks


def _is_trusted(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
    networks: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    return any(address.version == network.version and address in network for network in networks)


def resolve_client_ip(request: Request) -> str:
    """Resolve the client address, honoring forwarding only from a configured proxy."""

    peer = request.client.host if request.client is not None else ""
    try:
        peer_address = ipaddress.ip_address(peer)
    except ValueError:
        return "unknown"

    networks = _trusted_proxy_networks()
    if not _is_trusted(peer_address, networks):
        return peer_address.compressed

    forwarded_for = request.headers.get("x-forwarded-for", "")
    if not forwarded_for:
        return peer_address.compressed

    try:
        forwarded_addresses = [
            ipaddress.ip_address(value.strip()) for value in forwarded_for.split(",")
        ]
    except ValueError:
        return peer_address.compressed

    current_address = peer_address
    for forwarded_address in reversed(forwarded_addresses):
        if not _is_trusted(current_address, networks):
            break
        current_address = forwarded_address
    return current_address.compressed


def hash_client_ip(client_ip: str) -> str:
    """Return a keyed SHA-256 digest; the raw IP is never stored in the database."""

    secret = os.getenv("RATE_LIMIT_HMAC_SECRET", "").strip()
    if not secret:
        raise RateLimitConfigurationError("RATE_LIMIT_HMAC_SECRET is not configured.")
    return hmac.new(
        secret.encode("utf-8"),
        client_ip.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
