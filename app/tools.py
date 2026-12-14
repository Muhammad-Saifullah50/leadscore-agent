"""Database, DNS, website-enrichment, and deterministic scoring tools."""

import ipaddress
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from uuid import UUID

import dns.exception
import dns.resolver
import httpx
from pydantic import BaseModel

from app import database
from app.normalization import email_domain, normalize_domain, normalize_email
from app.tool_schemas import (
    CrmLookupResult,
    DomainVerificationResult,
    IcpScoreResult,
    WebsiteEnrichmentResult,
)

FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "yahoo.com",
        "outlook.com",
        "hotmail.com",
    }
)

DNS_TIMEOUT_SECONDS = 1.0
DNS_LIFETIME_SECONDS = 3.0
HTTP_TIMEOUT_SECONDS = 5.0
MAX_WEBSITE_BYTES = 1_000_000
MAX_REDIRECTS = 5

SENIORITY_POINTS = {
    "executive": 35,
    "director": 25,
    "manager": 15,
    "ic_or_student": 5,
}
COMPANY_FIT_POINTS = {
    "strong": 25,
    "moderate": 15,
    "poor": 0,
}
BUYING_INTENT_POINTS = {
    "high": 20,
    "medium": 10,
    "low": 0,
}


def _result(model: BaseModel) -> dict[str, object]:
    """Convert a typed result model into JSON-compatible tool output."""

    return model.model_dump(mode="json")


def check_crm_database(
    email: str,
    domain: str | None = None,
    exclude_run_id: UUID | str | None = None,
) -> dict[str, object]:
    """Check seeded CRM account domains and prior runs for a duplicate lead."""

    try:
        normalized_email = normalize_email(email)
        normalized_domain = email_domain(normalized_email)
        if domain is not None and normalize_domain(domain) != normalized_domain:
            raise ValueError("Email and domain do not match")
        parsed_run_id = UUID(str(exclude_run_id)) if exclude_run_id is not None else None
    except (ValueError, TypeError, AttributeError):
        return _result(
            CrmLookupResult(
                status="invalid_input",
                message="Email, domain, or run ID is invalid.",
            )
        )

    try:
        match = database.find_duplicate(
            normalized_email,
            normalized_domain,
            exclude_run_id=parsed_run_id,
        )
    except database.DatabaseNotReady:
        return _result(
            CrmLookupResult(
                status="unavailable",
                message="CRM database is unavailable.",
            )
        )

    if match is None:
        return _result(
            CrmLookupResult(
                status="ok",
                is_duplicate=False,
                message="No matching CRM account or prior email was found.",
            )
        )

    return _result(
        CrmLookupResult(
            status="ok",
            is_duplicate=True,
            match_type=match["match_type"],
            company_name=match.get("company_name"),
            account_status=match.get("account_status"),
            account_owner=match.get("account_owner"),
            message="A matching CRM account or prior email was found.",
        )
    )


def _resolve_mx_records(domain: str) -> list[str]:
    resolver = dns.resolver.Resolver()
    resolver.timeout = DNS_TIMEOUT_SECONDS
    resolver.lifetime = DNS_LIFETIME_SECONDS
    answer = resolver.resolve(
        domain,
        "MX",
        search=False,
        raise_on_no_answer=False,
        lifetime=DNS_LIFETIME_SECONDS,
    )
    if answer.rrset is None:
        return []
    return sorted({record.exchange.to_text(omit_final_dot=True) for record in answer})


def verify_email_and_domain(email: str) -> dict[str, object]:
    """Check the consumer-domain blocklist and corporate-domain MX records."""

    try:
        domain = email_domain(email)
    except (ValueError, TypeError, AttributeError):
        return _result(
            DomainVerificationResult(
                status="invalid_input",
                message="Email address is invalid.",
            )
        )

    if domain in FREE_EMAIL_DOMAINS:
        return _result(
            DomainVerificationResult(
                status="unverified",
                domain=domain,
                message="Consumer email providers are not accepted as corporate domains.",
            )
        )

    try:
        records = _resolve_mx_records(domain)
    except dns.resolver.NXDOMAIN:
        return _result(
            DomainVerificationResult(
                status="unverified",
                domain=domain,
                message="The email domain does not exist.",
            )
        )
    except dns.resolver.NoAnswer:
        records = []
    except (dns.exception.Timeout, dns.resolver.NoNameservers, OSError):
        return _result(
            DomainVerificationResult(
                status="unknown",
                domain=domain,
                message="DNS verification is temporarily unavailable.",
            )
        )
    except dns.exception.DNSException:
        return _result(
            DomainVerificationResult(
                status="unknown",
                domain=domain,
                message="DNS verification is temporarily unavailable.",
            )
        )
    if not records:
        return _result(
            DomainVerificationResult(
                status="unverified",
                domain=domain,
                message="No MX records were found for the email domain.",
            )
        )

    return _result(
        DomainVerificationResult(
            status="verified",
            domain=domain,
            mx_records=records,
            message="The domain has MX records.",
        )
    )


class _PageMetadataParser(HTMLParser):
    """Extract only the homepage title and meta description."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.description: str | None = None
        self._inside_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        attributes = {key.lower(): value for key, value in attrs}
        if normalized_tag == "title":
            self._inside_title = True
        elif normalized_tag == "meta":
            name = (attributes.get("name") or "").strip().lower()
            content = (attributes.get("content") or "").strip()
            if name == "description" and content:
                self.description = content

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title and data.strip():
            self.title_parts.append(data.strip())


def _clean_text(value: str | None, limit: int) -> str | None:
    if not value:
        return None
    cleaned = re.sub(
        r"\b(?:your\s+)?privacy choices\b|\bopt[-\s]?out icon\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t\r\n|•·-–—")
    return cleaned[:limit] or None


def _resolve_host_addresses(host: str) -> list[str]:
    resolver = dns.resolver.Resolver()
    resolver.timeout = DNS_TIMEOUT_SECONDS
    resolver.lifetime = DNS_LIFETIME_SECONDS
    addresses: set[str] = set()

    for record_type in ("A", "AAAA"):
        try:
            answer = resolver.resolve(
                host,
                record_type,
                search=False,
                raise_on_no_answer=False,
                lifetime=DNS_LIFETIME_SECONDS,
            )
        except dns.resolver.NoAnswer:
            continue
        for record in answer:
            addresses.add(record.address)

    return sorted(addresses)


class _UnsafeHost(ValueError):
    pass


class _HostUnavailable(ValueError):
    pass


def _validate_public_host(host: str) -> str:
    normalized_host = normalize_domain(host)
    if normalized_host == "localhost" or normalized_host.endswith(".localhost"):
        raise _UnsafeHost

    try:
        address = ipaddress.ip_address(normalized_host)
    except ValueError:
        addresses = _resolve_host_addresses(normalized_host)
    else:
        addresses = [str(address)]

    if not addresses:
        raise _HostUnavailable
    for address_text in addresses:
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError as exc:
            raise _HostUnavailable from exc
        if not address.is_global:
            raise _UnsafeHost
    return normalized_host


def _new_http_client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(HTTP_TIMEOUT_SECONDS),
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "CRM-Lead-Qualifier-Demo/1.0"},
    )


def _read_html_response(response: httpx.Response) -> bytes | None:
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "text/html":
        return None

    content_length = response.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_WEBSITE_BYTES:
                return None
        except ValueError:
            pass

    chunks: list[bytes] = []
    total_bytes = 0
    for chunk in response.iter_bytes():
        total_bytes += len(chunk)
        if total_bytes > MAX_WEBSITE_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _fetch_homepage(domain: str) -> tuple[str, bytes | None]:
    """Fetch a public HTTPS homepage while validating every redirect target."""

    current_url = f"https://{domain}/"
    with _new_http_client() as client:
        for redirect_count in range(MAX_REDIRECTS + 1):
            parsed_url = urlsplit(current_url)
            try:
                port = parsed_url.port
            except ValueError as exc:
                raise _UnsafeHost from exc
            if (
                parsed_url.scheme != "https"
                or not parsed_url.hostname
                or parsed_url.username is not None
                or parsed_url.password is not None
                or port not in (None, 443)
            ):
                raise _UnsafeHost

            _validate_public_host(parsed_url.hostname)
            with client.stream("GET", current_url) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location or redirect_count >= MAX_REDIRECTS:
                        return "unavailable", None
                    current_url = urljoin(current_url, location)
                    continue
                if response.status_code in {404, 410}:
                    return "not_found", None
                if not 200 <= response.status_code < 300:
                    return "unavailable", None
                content = _read_html_response(response)
                if content is None:
                    return "unavailable", None
                return "ok", content

    return "unavailable", None


def enrich_company_website(domain: str) -> dict[str, object]:
    """Fetch and summarize public homepage metadata for a verified company domain."""

    try:
        normalized_domain = normalize_domain(domain)
    except (ValueError, TypeError, AttributeError):
        return _result(
            WebsiteEnrichmentResult(
                status="invalid_input",
                message="Company domain is invalid.",
            )
        )

    try:
        status, content = _fetch_homepage(normalized_domain)
    except _UnsafeHost:
        return _result(
            WebsiteEnrichmentResult(
                status="unsafe_url",
                domain=normalized_domain,
                message="The website host or redirect is not a public HTTPS destination.",
            )
        )
    except (
        httpx.RequestError,
        dns.exception.DNSException,
        OSError,
        ValueError,
        _HostUnavailable,
    ):
        return _result(
            WebsiteEnrichmentResult(
                status="unavailable",
                domain=normalized_domain,
                message="Company website metadata is temporarily unavailable.",
            )
        )

    if status == "not_found":
        return _result(
            WebsiteEnrichmentResult(
                status="not_found",
                domain=normalized_domain,
                message="The company homepage was not found.",
            )
        )
    if status != "ok" or content is None:
        return _result(
            WebsiteEnrichmentResult(
                status="unavailable",
                domain=normalized_domain,
                message="Company website metadata is temporarily unavailable.",
            )
        )

    parser = _PageMetadataParser()
    try:
        parser.feed(content.decode("utf-8", errors="replace"))
    except ValueError:
        return _result(
            WebsiteEnrichmentResult(
                status="unavailable",
                domain=normalized_domain,
                message="Company website metadata could not be parsed.",
            )
        )

    title = _clean_text(" ".join(parser.title_parts), 250)
    description = _clean_text(parser.description, 500)
    if title is None and description is None:
        return _result(
            WebsiteEnrichmentResult(
                status="not_found",
                domain=normalized_domain,
                message="No homepage title or description metadata was found.",
            )
        )

    summary = _clean_text(" ".join(part for part in (title, description) if part), 500)
    return _result(
        WebsiteEnrichmentResult(
            status="ok",
            domain=normalized_domain,
            title=title,
            description=description,
            company_summary=summary,
            message="Homepage metadata was retrieved.",
        )
    )


def calculate_icp_score(
    is_duplicate: bool | None,
    domain_verified: bool | None,
    seniority: str | None,
    company_fit: str | None,
    buying_intent: str | None,
) -> dict[str, object]:
    """Calculate the ICP score deterministically; never trust model arithmetic."""

    if is_duplicate is True or domain_verified is False:
        return _result(
            IcpScoreResult(
                status="completed",
                score=10,
                tier="Disqualified",
                points={"hard_disqualifier": 10},
                message="A duplicate lead or unverified domain is a hard disqualifier.",
            )
        )

    missing: list[str] = []
    if is_duplicate is None:
        missing.append("duplicate_check")
    elif not isinstance(is_duplicate, bool):
        missing.append("valid_duplicate_check")
    if domain_verified is None:
        missing.append("domain_verification")
    elif not isinstance(domain_verified, bool):
        missing.append("valid_domain_verification")
    if seniority is None:
        missing.append("seniority")
    elif seniority not in SENIORITY_POINTS:
        missing.append("valid_seniority")
    if company_fit is None:
        missing.append("company_fit")
    elif company_fit not in COMPANY_FIT_POINTS:
        missing.append("valid_company_fit")
    if buying_intent is None:
        missing.append("buying_intent")
    elif buying_intent not in BUYING_INTENT_POINTS:
        missing.append("valid_buying_intent")

    if missing:
        return _result(
            IcpScoreResult(
                status="needs_review",
                missing_evidence=missing,
                message="A final score requires complete, valid evidence.",
            )
        )

    points = {
        "verified_domain": 20,
        "seniority": SENIORITY_POINTS[seniority],
        "company_fit": COMPANY_FIT_POINTS[company_fit],
        "buying_intent": BUYING_INTENT_POINTS[buying_intent],
    }
    score = min(sum(points.values()), 100)
    tier = _tier_for_score(score)
    return _result(
        IcpScoreResult(
            status="completed",
            score=score,
            tier=tier,
            points=points,
            message="ICP score calculated from verified evidence and classifications.",
        )
    )


def _tier_for_score(score: int) -> str:
    """Map a validated score to its business tier."""

    if not 0 <= score <= 100:
        raise ValueError("Score must be between 0 and 100")
    if score >= 75:
        return "Hot"
    if score >= 45:
        return "Warm"
    return "Disqualified"
