"""All HTTP traffic goes to a local transport. No Adzuna account or clock needed."""

import logging
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from scout.adzuna import Adzuna
from scout.listings import canonical, matches, parse_posting
from scout.state import JobsQuery

NOW = datetime(2026, 7, 1, 12, tzinfo=UTC)
QUERY = JobsQuery(title="Data Analyst", location="Bangalore", days=30, order="date")


def row(i=1, **changes):
    return {
        "id": i,
        "created": "2026-06-20T12:00:00Z",
        "title": "Senior <b>Data</b> Analyst",
        "location": {"display_name": "Bengaluru", "area": ["India", "Karnataka", "Bengaluru"]},
        "company": {"display_name": "Demo &amp; Co"},
        "description": "SQL &amp; Python",
        "redirect_url": f"https://example.org/job/{i}",
        "salary_min": "100000",
        "salary_max": 200000,
        "salary_is_predicted": "0",
        **changes,
    }


def run(*responses, target=50, existing=(), query=QUERY):
    sent, waits = [], []
    stream = iter(responses)

    def handle(request):
        sent.append(request)
        data = next(stream)
        if isinstance(data, Exception):
            raise data
        if isinstance(data, httpx.Response):
            return data
        return httpx.Response(200, json={"results": data})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        provider = Adzuna(
            client,
            "in",
            SecretStr("private-id"),
            SecretStr("private-key"),
            sleep=waits.append,
            clock=lambda: NOW,
        )
        result = provider.search(query, target, existing)
    return result, sent, waits


def test_request_and_counts_preserve_evidence_without_request_secrets(caplog):
    caplog.set_level(logging.INFO)
    result, sent, waits = run(
        [
            row(),
            row(2, title="Database Analyst"),
            row(3, created="2026-04-03T12:00:00Z"),
            row(4, location={"display_name": "Mumbai"}),
            row(),
            None,
        ]
    )
    assert len(sent) == 1 and not waits
    request = sent[0]
    assert request.method == "GET"
    assert request.url.host == "api.adzuna.com"
    assert request.url.path == "/v1/api/jobs/in/search/1"
    assert dict(request.url.params) == {
        "app_id": "private-id",
        "app_key": "private-key",
        "max_days_old": "30",
        "sort_by": "date",
        "content-type": "application/json",
        "results_per_page": "50",
        "what": "Data Analyst",
        "where": "Bangalore",
    }
    assert request.extensions["timeout"]["read"] == 10
    assert result.stats.model_dump() == dict(
        fetched_at=NOW.isoformat(),
        pages=1,
        requests=1,
        raw=6,
        invalid=1,
        excluded=3,
        duplicates=1,
        stop="exhausted",
    )
    (ad,) = result.postings
    assert ad.title == "Senior Data Analyst" and ad.location == "Bengaluru, Karnataka, India"
    assert ad.description == "SQL & Python" and ad.employer == "Demo & Co"
    assert ad.url == "https://example.org/job/1" and ad.source_id == "adzuna:1"
    assert ad.posted_at == "2026-06-20T12:00:00+00:00"
    assert (ad.salary_min, ad.salary_max, ad.salary_is_predicted) == (100000, 200000, False)
    assert "private-" not in result.model_dump_json() + caplog.text


@pytest.mark.parametrize(
    "flag,expected",
    [(1, True), ("true", True), (False, False), ("missing", None), (None, None)],
)
def test_predicted_flag_is_tristate_and_bad_pay_is_not_invented(flag, expected):
    ad = parse_posting(row(salary_min="nan", salary_max=-20, salary_is_predicted=flag))
    assert ad.salary_is_predicted is expected
    assert ad.salary_min is None and ad.salary_max is None
    assert parse_posting(row(salary_min=400000)).salary_max is None
    assert parse_posting(row(salary_max=None)).salary_min == 100000


@pytest.mark.parametrize(
    "changes",
    [
        {"title": []},
        {"location": None},
        {"created": "yesterday"},
        {"created": "2026-06-30"},
        {"created": "0001-01-01T00:00:00+12:00"},
        {"id": None, "company": None, "redirect_url": None},
    ],
)
def test_invalid_records_are_distinct_from_empty_results(changes):
    result, _, _ = run([row(**changes)])
    assert result.error and result.stats.invalid == 1
    empty, _, _ = run([])
    assert not empty.error and empty.stats.stop == "exhausted"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:example",
        "https://x:y@host/job",
        "https://[",
        "https://example.org?app_key=private-key",
    ],
)
def test_bad_links_are_not_forwarded(url):
    assert parse_posting(row(redirect_url=url)).url is None


def test_inclusive_window_and_us_state_aliases():
    ad = parse_posting(
        row(created="2026-06-01T17:30:00+05:30", location={"display_name": "Austin, TX"})
    )
    for location in ("Austin, Texas", "All of Texas", "Texas statewide"):
        assert matches(ad, QUERY.model_copy(update={"location": location}), NOW)
    for created in ("2026-06-01T11:59:59Z", "2026-07-01T12:00:01Z"):
        assert not matches(parse_posting(row(created=created)), QUERY, NOW)


def test_deduplicate_across_pages_and_rounds_without_merging_distinct_ids():
    prior = (parse_posting(row(1)),)
    first = [row(1, redirect_url=None)] * 49 + [row(2)]
    second = [row(3, redirect_url="HTTP://EXAMPLE.ORG/job/2/?utm_medium=x#part"), row(4)]
    result, sent, _ = run(first, second, target=3, existing=prior)
    assert [a.source_id for a in result.postings] == ["adzuna:2", "adzuna:4"]
    assert result.stats.duplicates == 50 and result.stats.stop == "target"
    assert [r.url.path[-1] for r in sent] == ["1", "2"]
    assert canonical("https://example.org?id=1") != canonical("https://example.org?id=2")


def test_url_and_fingerprint_fallbacks():
    no_id = row(id=None)
    no_url = row(id=None, redirect_url=None)
    result, _, _ = run([no_id, no_id, no_url, no_url])
    first, second = result.postings
    assert first.source_id.startswith("url:") and second.source_id.startswith("fingerprint:")
    assert result.stats.duplicates == 2


def test_max_pages_and_relevance_uses_default_sort():
    query = QUERY.model_copy(update={"order": "relevance"})
    result, sent, _ = run(*([[row()] * 50] * 5), query=query)
    assert result.stats.stop == "page_limit" and result.stats.requests == 5
    assert result.stats.raw == 250 and result.stats.duplicates == 249
    assert "sort_by" not in sent[0].url.params


def test_target_is_a_threshold_and_never_fetches_the_next_page_unnecessarily():
    result, sent, _ = run([row(i) for i in range(50)], target=3)
    assert len(sent) == 1 and len(result.postings) == 50


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("private-key"),
        httpx.Response(503),
        httpx.Response(408),
        httpx.Response(429, headers={"Retry-After": "1"}),
    ],
)
def test_transient_retry_is_per_page(failure):
    result, sent, waits = run(failure, [row()] * 50, failure, [row(2)])
    assert not result.error and len(result.postings) == 2
    assert [r.url.path[-1] for r in sent] == ["1", "1", "2", "2"]
    assert result.stats.requests == 4 and result.stats.pages == 2 and len(waits) == 2
    assert waits == ([1, 1] if getattr(failure, "status_code", 0) == 429 else [0.5, 0.5])


def test_retry_exhaustion_preserves_earlier_pages_and_redacts_details():
    result, sent, waits = run(
        [row()] * 50, httpx.ReadTimeout("private-key"), httpx.ConnectError("private-key")
    )
    assert result.error and "private-" not in result.model_dump_json()
    assert len(sent) == 3 and len(waits) == 1
    assert result.stats.stop == "error" and len(result.postings) == 1


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(401, text="private-key"),
        httpx.Response(403),
        httpx.Response(302),
        httpx.Response(429, headers={"Retry-After": "120"}),
        httpx.Response(200, text="invalid"),
        httpx.Response(200, json={"results": {}}),
        httpx.Response(200, json=[]),
    ],
)
def test_no_retry_on_auth_redirect_long_backoff_or_invalid_payload(failure):
    result, sent, waits = run(failure)
    assert len(sent) == 1 and not waits and result.error
    assert result.stats.stop == "error" and result.stats.pages == 0
    assert "private-key" not in result.model_dump_json()


def test_oversized_page_does_not_bypass_budget():
    result, sent, _ = run([row(i) for i in range(51)])
    assert len(sent) == 1 and result.error and not result.postings


def test_terminal_controls_are_stripped_from_evidence():
    ad = parse_posting(row(title="Data &#27; Analyst", id="123\x1b[31m"))
    assert ad.title == "Data Analyst" and "\x1b" not in ad.source_id


def test_fingerprint_separates_country_window_and_location_but_not_sort():
    variant = QUERY.model_copy(update={"order": "relevance", "title": "DATA   Analyst"})
    assert variant.fingerprint("in") == QUERY.fingerprint("in")
    assert (
        len(
            {
                QUERY.fingerprint("us"),
                QUERY.fingerprint("in"),
                QUERY.model_copy(update={"days": 60}).fingerprint("in"),
                QUERY.model_copy(update={"location": "Pune"}).fingerprint("in"),
            }
        )
        == 4
    )


def test_malformed_later_page_preserves_earlier_records_as_partial():
    result, sent, waits = run([row(i) for i in range(50)], [{"title": None}] * 50, target=100)
    assert result.stats.stop == "error" and result.error
    assert len(result.postings) == 50 and result.stats.invalid == 50
    assert len(sent) == 2 and not waits


def test_unpaired_surrogate_in_provider_copy_cannot_break_utf8_or_checkpoints():
    import json

    response = httpx.Response(
        200, content=json.dumps({"results": [row(description="SQL\ud800 Python")]}).encode()
    )
    result, _, _ = run(response)
    assert result.postings[0].description == "SQL Python"
    assert "SQL Python" in result.model_dump_json()


def test_corrupt_nested_payload_is_a_source_failure_without_retry():
    response = httpx.Response(200, content=b"[" * 4000 + b"]" * 4000)
    result, sent, waits = run(response)
    assert result.error and result.stats.stop == "error"
    assert len(sent) == 1 and not waits
