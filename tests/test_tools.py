import dns.exception
import dns.resolver
import httpx
import pytest

from app import database, tools


def test_check_crm_database_matches_normalized_email_and_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, object]] = []

    def find_duplicate(
        email: str,
        domain: str | None,
        exclude_run_id: object = None,
    ) -> dict[str, str]:
        calls.append((email, domain or "", exclude_run_id))
        return {
            "match_type": "crm_account_domain",
            "company_name": "Northstar Systems (Demo)",
            "account_status": "customer",
            "account_owner": "Demo Account Team",
        }

    monkeypatch.setattr(database, "find_duplicate", find_duplicate)

    result = tools.check_crm_database(
        "Taylor@Northstar.Example.",
        "NORTHSTAR.EXAMPLE.",
    )

    assert result["status"] == "ok"
    assert result["is_duplicate"] is True
    assert result["match_type"] == "crm_account_domain"
    assert calls == [("taylor@northstar.example", "northstar.example", None)]


def test_check_crm_database_returns_not_duplicate_when_no_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(database, "find_duplicate", lambda *args, **kwargs: None)

    result = tools.check_crm_database("taylor@customer.example")

    assert result["status"] == "ok"
    assert result["is_duplicate"] is False
    assert result["match_type"] is None


def test_check_crm_database_returns_unavailable_without_claiming_no_duplicate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(*args: object, **kwargs: object) -> None:
        raise database.DatabaseNotReady("Neon PostgreSQL is unavailable.")

    monkeypatch.setattr(database, "find_duplicate", unavailable)

    result = tools.check_crm_database("taylor@customer.example")

    assert result["status"] == "unavailable"
    assert result["is_duplicate"] is None


def test_check_crm_database_rejects_mismatched_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_call(*args: object, **kwargs: object) -> None:
        pytest.fail("Database lookup should not run for a mismatched domain.")

    monkeypatch.setattr(database, "find_duplicate", unexpected_call)

    result = tools.check_crm_database(
        "taylor@customer.example",
        "other.example",
    )

    assert result["status"] == "invalid_input"
    assert result["is_duplicate"] is None


def test_verify_email_and_domain_rejects_consumer_provider_without_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_lookup(domain: str) -> list[str]:
        pytest.fail(f"DNS should not run for a consumer provider: {domain}")

    monkeypatch.setattr(tools, "_resolve_mx_records", unexpected_lookup)

    result = tools.verify_email_and_domain("taylor@gmail.com")

    assert result["status"] == "unverified"
    assert result["domain"] == "gmail.com"
    assert result["mx_records"] == []


def test_verify_email_and_domain_accepts_mx_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tools,
        "_resolve_mx_records",
        lambda domain: ["mx1.customer.example", "mx2.customer.example"],
    )

    result = tools.verify_email_and_domain("taylor@customer.example")

    assert result["status"] == "verified"
    assert result["mx_records"] == ["mx1.customer.example", "mx2.customer.example"]


def test_verify_email_and_domain_marks_missing_mx_as_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tools, "_resolve_mx_records", lambda domain: [])

    result = tools.verify_email_and_domain("taylor@customer.example")

    assert result["status"] == "unverified"
    assert result["mx_records"] == []


def test_verify_email_and_domain_marks_nxdomain_as_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def nxdomain(domain: str) -> list[str]:
        raise dns.resolver.NXDOMAIN()

    monkeypatch.setattr(tools, "_resolve_mx_records", nxdomain)

    result = tools.verify_email_and_domain("taylor@customer.example")

    assert result["status"] == "unverified"


@pytest.mark.parametrize(
    "dns_error",
    [
        dns.exception.Timeout,
        dns.resolver.NoNameservers,
    ],
)
def test_verify_email_and_domain_marks_dns_outages_unknown(
    monkeypatch: pytest.MonkeyPatch,
    dns_error: type[Exception],
) -> None:
    def dns_failure(domain: str) -> list[str]:
        raise dns_error()

    monkeypatch.setattr(tools, "_resolve_mx_records", dns_failure)

    result = tools.verify_email_and_domain("taylor@customer.example")

    assert result["status"] == "unknown"
    assert result["domain"] == "customer.example"


def test_verify_email_and_domain_rejects_invalid_email() -> None:
    result = tools.verify_email_and_domain("not-an-email")

    assert result["status"] == "invalid_input"


def client_for(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(
        transport=handler,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(1.0),
    )


def test_enrich_company_website_extracts_title_and_description(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=(
                b"<html><head><title> Customer  Platform </title>"
                b'<meta name="description" content="Tools for engineering teams">'
                b"</head></html>"
            ),
            request=request,
        )

    monkeypatch.setattr(tools, "_validate_public_host", lambda host: host)
    monkeypatch.setattr(tools, "_new_http_client", lambda: client_for(httpx.MockTransport(handler)))

    result = tools.enrich_company_website("customer.example")

    assert result["status"] == "ok"
    assert result["title"] == "Customer Platform"
    assert result["description"] == "Tools for engineering teams"
    assert result["company_summary"] == "Customer Platform Tools for engineering teams"


def test_company_metadata_removes_common_consent_navigation_noise() -> None:
    cleaned = tools._clean_text(
        "Microsoft – AI, Cloud, Productivity, Gaming & Apps "
        "Your Privacy Choices Opt-Out Icon Your Privacy Choices Opt-Out Icon",
        limit=250,
    )

    assert cleaned == "Microsoft – AI, Cloud, Productivity, Gaming & Apps"


def test_enrich_company_website_returns_unknown_for_unreachable_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    monkeypatch.setattr(tools, "_validate_public_host", lambda host: host)
    monkeypatch.setattr(tools, "_new_http_client", lambda: client_for(httpx.MockTransport(handler)))

    result = tools.enrich_company_website("customer.example")

    assert result["status"] == "unavailable"
    assert result["company_summary"] is None


def test_enrich_company_website_blocks_private_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested: list[str] = []
    checked_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(
            302,
            headers={"location": "https://127.0.0.1/admin"},
            request=request,
        )

    def validate_host(host: str) -> str:
        checked_hosts.append(host)
        if host == "127.0.0.1":
            raise tools._UnsafeHost
        return host

    monkeypatch.setattr(tools, "_validate_public_host", validate_host)
    monkeypatch.setattr(tools, "_new_http_client", lambda: client_for(httpx.MockTransport(handler)))

    result = tools.enrich_company_website("customer.example")

    assert result["status"] == "unsafe_url"
    assert checked_hosts == ["customer.example", "127.0.0.1"]
    assert len(requested) == 1


def test_enrich_company_website_reports_not_found_for_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, request=request)

    monkeypatch.setattr(tools, "_validate_public_host", lambda host: host)
    monkeypatch.setattr(tools, "_new_http_client", lambda: client_for(httpx.MockTransport(handler)))

    result = tools.enrich_company_website("customer.example")

    assert result["status"] == "not_found"
    assert result["company_summary"] is None


def test_enrich_company_website_rejects_private_ip() -> None:
    result = tools.enrich_company_website("127.0.0.1")

    assert result["status"] == "unsafe_url"


def test_calculate_icp_score_returns_maximum_hot_score() -> None:
    result = tools.calculate_icp_score(
        is_duplicate=False,
        domain_verified=True,
        seniority="executive",
        company_fit="strong",
        buying_intent="high",
    )

    assert result["status"] == "completed"
    assert result["score"] == 100
    assert result["tier"] == "Hot"
    assert sum(result["points"].values()) == 100


def test_calculate_icp_score_uses_exact_tier_boundaries() -> None:
    assert tools._tier_for_score(44) == "Disqualified"
    assert tools._tier_for_score(45) == "Warm"
    assert tools._tier_for_score(74) == "Warm"
    assert tools._tier_for_score(75) == "Hot"


@pytest.mark.parametrize(
    ("is_duplicate", "domain_verified"),
    [(True, True), (False, False), (True, False)],
)
def test_calculate_icp_score_caps_hard_disqualifiers(
    is_duplicate: bool,
    domain_verified: bool,
) -> None:
    result = tools.calculate_icp_score(
        is_duplicate=is_duplicate,
        domain_verified=domain_verified,
        seniority="executive",
        company_fit="strong",
        buying_intent="high",
    )

    assert result["score"] == 10
    assert result["tier"] == "Disqualified"


@pytest.mark.parametrize(
    ("is_duplicate", "domain_verified", "seniority", "company_fit", "buying_intent"),
    [
        (None, True, "executive", "strong", "high"),
        (False, None, "executive", "strong", "high"),
        (False, True, None, "strong", "high"),
        (False, True, "executive", None, "high"),
        (False, True, "executive", "strong", None),
    ],
)
def test_calculate_icp_score_requires_complete_evidence(
    is_duplicate: bool | None,
    domain_verified: bool | None,
    seniority: str | None,
    company_fit: str | None,
    buying_intent: str | None,
) -> None:
    result = tools.calculate_icp_score(
        is_duplicate,
        domain_verified,
        seniority,
        company_fit,
        buying_intent,
    )

    assert result["status"] == "needs_review"
    assert result["score"] is None
    assert result["tier"] is None
    assert result["missing_evidence"]


def test_calculate_icp_score_returns_warm_at_45_points() -> None:
    result = tools.calculate_icp_score(
        is_duplicate=False,
        domain_verified=True,
        seniority="ic_or_student",
        company_fit="poor",
        buying_intent="high",
    )

    assert result["score"] == 45
    assert result["tier"] == "Warm"


def test_calculate_icp_score_marks_invalid_classification_for_review() -> None:
    result = tools.calculate_icp_score(
        is_duplicate=False,
        domain_verified=True,
        seniority="chief wizard",
        company_fit="strong",
        buying_intent="high",
    )

    assert result["status"] == "needs_review"
    assert "valid_seniority" in result["missing_evidence"]


def test_calculate_icp_score_rejects_non_boolean_evidence() -> None:
    result = tools.calculate_icp_score(
        is_duplicate="false",  # type: ignore[arg-type]
        domain_verified=True,
        seniority="executive",
        company_fit="strong",
        buying_intent="high",
    )

    assert result["status"] == "needs_review"
    assert result["score"] is None
    assert "valid_duplicate_check" in result["missing_evidence"]
