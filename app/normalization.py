"""Shared normalization for submitted email addresses and domains."""

import re

_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_domain(value: str) -> str:
    """Return a lowercase ASCII domain, rejecting URLs and malformed hostnames."""

    domain = value.strip().rstrip(".")
    if not domain or "/" in domain or ":" in domain or "@" in domain:
        raise ValueError("Invalid domain")

    try:
        normalized = domain.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("Invalid domain") from exc

    labels = normalized.split(".")
    if (
        len(normalized) > 253
        or len(labels) < 2
        or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
    ):
        raise ValueError("Invalid domain")
    return normalized


def normalize_email(value: str) -> str:
    """Normalize an email for exact duplicate matching."""

    email = value.strip()
    if email.count("@") != 1:
        raise ValueError("Invalid email")

    local_part, domain = email.rsplit("@", 1)
    if not local_part:
        raise ValueError("Invalid email")
    return f"{local_part.casefold()}@{normalize_domain(domain)}"


def email_domain(value: str) -> str:
    """Extract and normalize the domain portion of an email address."""

    normalized_email = normalize_email(value)
    return normalized_email.rsplit("@", 1)[1]
