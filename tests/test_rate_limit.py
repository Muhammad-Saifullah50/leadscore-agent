import pytest
from starlette.requests import Request

from app.rate_limit import (
    RateLimitConfigurationError,
    hash_client_ip,
    resolve_client_ip,
)


def build_request(peer_ip: str, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/qualify",
        "headers": headers,
        "client": (peer_ip, 12345),
    }
    return Request(scope)


def test_untrusted_peer_cannot_choose_rate_limit_ip_with_forwarded_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")

    client_ip = resolve_client_ip(build_request("198.51.100.10", "203.0.113.99"))

    assert client_ip == "198.51.100.10"


def test_trusted_proxy_chain_resolves_first_untrusted_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")

    client_ip = resolve_client_ip(build_request("10.0.0.5", "203.0.113.7, 10.0.0.4"))

    assert client_ip == "203.0.113.7"


def test_trusted_proxy_without_forwarding_header_uses_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")

    assert resolve_client_ip(build_request("10.0.0.5")) == "10.0.0.5"


def test_malformed_forwarded_header_falls_back_to_proxy_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")

    assert resolve_client_ip(build_request("10.0.0.5", "not-an-ip")) == "10.0.0.5"


def test_client_ip_hash_is_keyed_and_does_not_expose_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    first_hash = hash_client_ip("203.0.113.7")

    assert len(first_hash) == 64
    assert "203.0.113.7" not in first_hash
    assert hash_client_ip("203.0.113.7") == first_hash

    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "another-secret")
    assert hash_client_ip("203.0.113.7") != first_hash


def test_missing_hmac_secret_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RATE_LIMIT_HMAC_SECRET", raising=False)

    with pytest.raises(RateLimitConfigurationError, match="not configured"):
        hash_client_ip("203.0.113.7")
