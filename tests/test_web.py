"""Exercise real HTTP routing and LangGraph interrupts without provider calls."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scout.live import REQUIRED
from scout.render import markdown
from scout.report import MarketBrief
from scout.web import COOKIE, create_app

CLEAR = "Data Analyst, Austin, Texas"
SCOPE = "Engineer, Texas"
HEADERS = {"X-Scout": "1"}


def connect(app, cookies=None):
    return TestClient(app, base_url="http://localhost", headers=HEADERS, cookies=cookies)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in REQUIRED:
        monkeypatch.delenv(key, raising=False)
    with connect(create_app(tmp_path / "web")) as c:
        assert c.get("/api/workspace").status_code == 200
        yield c


def start(c, scope=CLEAR, **params):
    response = c.post("/api/runs", json={"request": scope, **params})
    assert response.status_code == 200
    return response.json()


def endpoint(turn):
    return "/api/runs/" + turn["thread_id"]


def reply(c, turn, payload, code=200):
    r = c.post(
        endpoint(turn) + "/resume",
        json={"interrupt_id": turn["interrupt_id"], "reply": payload},
    )
    assert r.status_code == code
    return r.json()


def test_bundled_assets_and_sample_are_offline(client):
    home = client.get("/")
    assert home.status_code == 200 and "Talent Market Scout" in home.text
    assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
    for asset in (
        "app.css",
        "app.js",
        "skyline.svg",
        "compass.svg",
        "contours.svg",
        "inter-400.woff",
        "inter-700.woff",
        "OFL.txt",
    ):
        assert client.get("/static/" + asset).status_code == 200
    data = client.get("/api/workspace").json()
    assert not data["live"] and data["history"] == []
    sample = data["sample"]
    assert sample["charts"]["employers"] == 3
    assert sample["charts"]["skills"][0]["count"] == 7
    assert len(sample["charts"]["named_ids"]) == 10
    for fmt in ("md", "json"):
        actual = client.get(endpoint(sample) + "/brief." + fmt)
        expected = (
            Path(__file__).resolve().parents[1] / "docs/sprints/05/brief" / ("brief." + fmt)
        )
        assert actual.content == expected.read_bytes()


def test_restart_mid_clarification_and_approval(client, tmp_path):
    first = start(client, SCOPE)
    assert first["status"] == "clarification_required" and first["search_count"] == 0
    assert len(first["questions"]) == 2
    with connect(create_app(tmp_path / "web"), dict(client.cookies)) as resumed:
        assert resumed.get(endpoint(first)).json() == first
        second = reply(resumed, first, {"role": "Data Engineer"})
        assert len(second["questions"]) == 1
        reply(client, first, {"location": "Austin"}, 409)
        review = reply(client, second, {"location": "Austin, Texas"})
        assert review["status"] == "review_required" and not review["search_count"]
        assert resumed.get(endpoint(first)).json()["interrupt_id"] == review["interrupt_id"]
        done = reply(resumed, review, {"action": "edit", "target": 7, "days": 7})
        assert done["status"] == "brief_ready" and done["search_count"] == 1
        assert len(done["brief"]["sources"]) == 7
        # Both original prompts plus the one unanswered field asked again.
        answers = [q["answer"] for q in done["brief"]["run_notes"]["questions"]]
        assert answers == ["Data Engineer", None, "Austin, Texas"]
        assert done["brief"]["run_notes"]["review"] == "edit"
        assert done["thread_id"] == first["thread_id"]
        reply(client, review, {"action": "approve"}, 409)
        assert client.get(endpoint(first)).json() == done
        assert len(done["history"]) == 1


@pytest.mark.parametrize(
    "scope", ["Business Analyst, Austin", "Data Analyst, Delhi", "Data Engineer, London"]
)
def test_sample_does_not_impersonate_another_market(client, scope):
    result = start(client, scope, review=False)
    assert result["status"] == "no_results" and result["unique_records"] == 0
    assert not result.get("brief")
    assert client.get(endpoint(result) + "/brief.md").status_code == 409


@pytest.mark.parametrize(
    "days,target,status",
    [(3, 3, "brief_ready"), (4, 6, "partial_brief"), (10, 20, "partial_brief")],
)
def test_edited_windows_partial_results_and_pay_gate(client, days, target, status):
    review = start(client)
    result = reply(client, review, {"action": "edit", "days": days, "target": target})
    assert result["status"] == status
    assert result["unique_records"] == days
    assert bool(result["brief"]["recommendations"]["salary_band"]) == (days >= 5)
    assert result["brief"]["run_notes"]["partial"] == (days < target)


def test_cancellation_and_unresolved_scope(client):
    review = start(client)
    assert client.get(endpoint(review) + "/brief.json").status_code == 409
    cancelled = reply(client, review, {"action": "cancel"})
    assert cancelled["status"] == "cancelled" and cancelled["search_count"] == 0
    first = start(client, SCOPE)
    second = reply(client, first, {"role": "unknown"})
    stop = reply(client, second, {"role": "unknown"})
    assert stop["status"] == "needs_input" and stop["search_count"] == 0
    assert len(stop["history"]) == 2 and stop["history"][0]["thread_id"] == first["thread_id"]


@pytest.mark.parametrize(
    "bad",
    [
        {"action": "approve", "days": 30},
        {"action": "edit", "target": 0},
        {"action": "edit", "days": 61},
        {"action": "edit", "days": "5"},
        {"action": "delete"},
        {"action": "cancel", "country": "us"},
        {"location": "Austin"},
    ],
)
def test_invalid_decision_does_not_advance(client, bad):
    t = start(client)
    reply(client, t, bad, 422)
    assert client.get(endpoint(t)).json() == t
    assert reply(client, t, {"action": "approve"})["status"] == "brief_ready"


@pytest.mark.parametrize(
    "bad",
    [
        {"request": "  "},
        {"request": CLEAR, "country": "xx"},
        {"request": CLEAR, "review": "no"},
        {"request": CLEAR, "credential": "private-key"},
        {"request": CLEAR * 20},
    ],
)
def test_invalid_requests_do_not_reflect_private_input(client, bad):
    r = client.post("/api/runs", json=bad)
    assert r.status_code == 422 and "private-key" not in r.text
    assert client.get("/api/workspace").json()["history"] == []


def test_cookie_separation_and_cross_origin_protection(client):
    first = start(client)
    with connect(client.app) as other:
        assert other.get(endpoint(first)).status_code == 403
        response = other.get("/api/workspace")
        assert all(
            flag in response.headers["set-cookie"] for flag in ("HttpOnly", "SameSite=strict")
        )
        assert other.cookies[COOKIE] != client.cookies[COOKIE]
        assert not response.json()["history"]
        assert other.get(endpoint(first)).status_code == 404
        reply(other, first, {"action": "approve"}, 404)
        assert other.get(endpoint(first) + "/brief.json").status_code == 404
        assert (
            other.post(
                "/api/runs", json={"request": CLEAR}, headers={"Origin": "https://example.org"}
            ).status_code
            == 403
        )
        assert other.get("/", headers={"Host": "example.org"}).status_code == 400
        other.headers.pop("X-Scout")
        assert other.post("/api/runs", json={"request": CLEAR}).status_code == 403


def test_reject_missing_live_config_without_substitution(client):
    r = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "country": "in"})
    assert r.status_code == 409 and not client.get("/api/workspace").json()["history"]


def test_failure_messages_are_private(client, monkeypatch):
    def fail(*args):
        raise RuntimeError("private provider response")

    monkeypatch.setattr("scout.web.adapter", fail)
    r = client.post("/api/runs", json={"request": CLEAR})
    assert r.status_code == 503 and "private provider response" not in r.text


def test_browser_downloads_match_stored_report(client):
    t = start(client, review=False)
    assert t["brief"]["run_notes"]["review"] == "automatic"
    assert not {"listings", "batches", "metrics"} & t.keys()
    assert "PostgreSQL" in str(t["charts"]["quotes"])
    for fmt in ("json", "md"):
        response = client.get(endpoint(t) + "/brief." + fmt)
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-disposition"] == f'attachment; filename="brief.{fmt}"'
        if fmt == "json":
            assert json.loads(response.text) == t["brief"]
        else:
            assert response.text == markdown(MarketBrief.model_validate(t["brief"]))
    assert client.get(endpoint(t) + "/brief.html").status_code == 422
