"""Prove the review contract on small, incomplete and large samples."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from scout.brief import make_brief, outlook
from scout.evidence import confidence
from scout.graph import build_graph
from scout.metrics import demand
from scout.offline import OfflineSteps, analysis_fixture, sample
from scout.render import export, markdown
from scout.report import MarketBrief
from scout.sessions import Sessions
from scout.state import FetchResult, PlanReview, Posting, RunPolicy

REQUEST = "Data Analyst, Austin, Texas"
NOW = datetime(2026, 7, 1, 12, tzinfo=UTC)


def run(steps=None, target=10, review=False, request=REQUEST):
    graph = build_graph(
        steps or OfflineSteps(results=(analysis_fixture(),)),
        RunPolicy(brief=True, target=target, review_required=review),
    )
    return graph.invoke({"raw_request": request})


@pytest.mark.parametrize(
    "count,covered,total,partial,expected",
    [
        (0, 0, 10, False, "Low"),
        (9, 9, 9, False, "Low"),
        (10, 10, 10, False, "Medium"),
        (29, 29, 29, False, "Medium"),
        (30, 30, 30, False, "High"),
        (30, 30, 60, False, "High"),
        (30, 30, 61, False, "Medium"),
        (30, 30, 31, True, "Medium"),
        (30, 30, 62, True, "Medium"),
        (10, 10, 11, True, "Low"),
        (1, 1, 200, True, "Low"),
    ],
)
def test_confidence_boundaries(count, covered, total, partial, expected):
    assert confidence(count, covered, total, partial) == expected


def population(total, eligible, active):
    records = []
    for i in range(total):
        date = NOW - timedelta(days=7 if i < active else 8)
        records.append(
            Posting(
                source_id=str(i),
                posted_at=date.isoformat(),
                employer=f"Employer {i}" if i < eligible else None,
            )
        )
    return demand(records, NOW)


@pytest.mark.parametrize(
    "active,label",
    [
        (0, "Favourable"),
        (4, "Favourable"),
        (5, "Competitive"),
        (14, "Competitive"),
        (15, "Hard to fill"),
    ],
)
def test_outlook_uses_only_seven_day_employer_count(active, label):
    result = outlook(population(30, 30, active), False)
    assert result.label == label and result.active_employers == active
    assert not result.assumption and result.confidence == "High"
    assert len(result.eligible_ids) == 30 and len(result.active_ids) == active


@pytest.mark.parametrize(
    "total,eligible,low",
    [(29, 29, True), (40, 31, True), (40, 32, False), (30, 30, False), (100, 0, True)],
)
def test_both_coverage_gates_are_required(total, eligible, low):
    result = outlook(population(total, eligible, 16), True)
    assert result.assumption is low
    assert result.label == ("Competitive" if low else "Hard to fill")
    assert result.confidence == ("Low" if low else "Medium")


def test_many_ads_per_employer_count_once():
    ads = [
        Posting(
            source_id=str(i),
            posted_at=NOW.isoformat(),
            employer=" ExAmple   co " if i % 2 else "Example Co",
        )
        for i in range(35)
    ]
    result = outlook(demand(ads, NOW), False)
    assert result.active_employers == 1 and result.label == "Favourable"
    assert len(result.active_ids) == 35


def test_evidence_ids_and_recommendations_are_consistent():
    state = run()
    assert state["status"] == "brief_ready"
    brief = state["brief"]
    assert MarketBrief.model_validate_json(brief.model_dump_json()) == brief
    assert brief.run_notes.summary_source == "template" and not brief.run_notes.partial
    assert brief.summary_metric_ids == ["volume", "skill.1", "pay.range"]
    assert brief.recommendations.top_skills == ["SQL", "Python", "Excel"]
    band = brief.recommendations.salary_band
    assert (band.currency, band.lower, band.median, band.upper) == ("USD", 80000, 90000, 100000)
    by_key = {f.metric_id: f for f in brief.insights}
    assert by_key["volume"].support == 10 and by_key["volume"].confidence == "Medium"
    assert by_key["pay.range"].confidence == "Low" and by_key["pay.range"].support == 5
    assert by_key["skill.1"].support == 7 and by_key["recency"].support == 7
    for f in brief.insights:
        assert len(set(f.posting_ids)) == f.support and f.support <= f.denominator
        assert set(f.posting_ids) <= state["postings"].keys()
    assert [s.source_id for s in brief.sources if "SQL" in s.skill_quotes] == by_key[
        "skill.1"
    ].posting_ids
    assert brief.sources[5].pay_exclusion == "predicted"


@pytest.mark.parametrize("count", [1, 4, 5])
def test_pay_recommendation_gate(count):
    rows = analysis_fixture().postings[:count]
    b = run(OfflineSteps(results=(FetchResult(postings=rows),)), target=count)["brief"]
    assert (b.recommendations.salary_band is not None) == (count == 5)
    if count < 5:
        assert "Confirm the budget" in markdown(b)


def test_no_pay_no_skill_data_and_missing_dates_are_not_zero_market_estimates():
    b = run(OfflineSteps(results=(sample(1, 2),)), 2)["brief"]
    assert b.hiring_outlook.assumption and not b.recommendations.top_skills
    assert b.recommendations.salary_band is None
    assert b.as_of is None and "Posting dates were insufficient" in markdown(b)
    assert "No ad supported" in markdown(b)
    assert "USD 0" not in markdown(b)


def test_only_valid_ids_reach_the_summary():
    state = run()
    select = Mock(return_value={"highlights": ["recency"]})
    b = make_brief(state, select)
    assert b.summary_metric_ids == ["volume", "recency"]
    assert b.run_notes.summary_source == "gemini"
    supplied = select.call_args.args[0]
    assert "posting_ids" not in supplied and "fixture:" not in supplied
    assert b.summary.endswith(json.loads(supplied)["recency"]["finding"])
    assert b.recommendations == state["brief"].recommendations


@pytest.mark.parametrize(
    "output",
    [
        {},
        None,
        "A fabricated salary of 999999",
        {"highlights": []},
        {"highlights": ["volume"]},
        {"highlights": ["skill.1", "skill.1"]},
        {"highlights": ["pay.range", "recency", "skill.1"]},
        {"highlights": ["fake.999999"]},
        {"highlights": ["recency"], "salary": 999999},
        {"highlights": [True]},
    ],
)
def test_invalid_model_selection_is_replaced_without_accepting_prose(output):
    state = run()
    select = Mock(return_value=output)
    brief = make_brief(state, select)
    select.assert_called_once()
    assert (
        brief.summary == state["brief"].summary and brief.run_notes.summary_source == "fallback"
    )
    assert "999999" not in brief.model_dump_json()
    assert "verified template" in markdown(brief)


def test_model_exception_does_not_leak_or_erase_evidence():
    state = run()
    b = make_brief(state, Mock(side_effect=RuntimeError("secret URL")))
    assert "secret URL" not in b.model_dump_json() and b.run_notes.summary_source == "fallback"
    assert b.sources == state["brief"].sources


@pytest.mark.parametrize("bad", ["salary", "count", "name", "date", "pretend_complete"])
def test_recompute_before_model_or_render(bad):
    state = run()
    m = state["metrics"]
    match bad:
        case "salary":
            state["metrics"] = m.model_copy(
                update={"pay": m.pay.model_copy(update={"median": 999999})}
            )
        case "count":
            state["metrics"] = m.model_copy(
                update={"demand": m.demand.model_copy(update={"count": 99})}
            )
        case "name":
            m.skills.ranking[0].posting_ids.pop()
        case "date":
            state["postings"]["fixture:01"] = state["postings"]["fixture:01"].model_copy(
                update={"posted_at": None}
            )
        case "pretend_complete":
            state["plan"] = state["plan"].model_copy(update={"target": 1000})
    selector = Mock()
    with pytest.raises(ValueError, match="disagree"):
        make_brief(state, selector)
    selector.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        "summary",
        "support",
        "unknown",
        "skill",
        "salary",
        "sources",
        "outlook",
        "plausible_band",
        "label",
        "employers",
        "confidence",
        "coverage",
        "date",
    ],
)
def test_invalid_payload_rejected(change):
    raw = run()["brief"].model_dump(mode="json")
    match change:
        case "summary":
            raw["summary"] = "Unverified salary 999999"
        case "support":
            raw["insights"][0]["support"] = 0
        case "unknown":
            raw["insights"][0]["posting_ids"][0] = "unknown"
        case "skill":
            raw["recommendations"]["top_skills"][0] = "Imaginary"
        case "salary":
            raw["recommendations"]["salary_band"]["upper"] = 1
        case "sources":
            raw["sources"].pop()
        case "outlook":
            raw["hiring_outlook"]["label"] = "Maybe"
        case "plausible_band":
            raw["recommendations"]["salary_band"]["upper"] += 100
        case "label":
            raw["hiring_outlook"]["label"] = "Favourable"
        case "employers":
            raw["hiring_outlook"]["active_employers"] += 1
        case "confidence":
            raw["insights"][0]["confidence"] = "High"
        case "coverage":
            raw["insights"][1]["denominator"] -= 1
        case "date":
            raw["sources"][0]["posted_at"] = None
    with pytest.raises(ValidationError):
        MarketBrief.model_validate(raw)


@pytest.mark.parametrize(
    "source,review,scope,status",
    [
        (OfflineSteps(results=(sample(),)), False, REQUEST, "no_results"),
        (OfflineSteps(results=(sample(error="timeout"),)), False, REQUEST, "source_failed"),
        (OfflineSteps(decision=PlanReview(action="cancel")), True, REQUEST, "cancelled"),
        (OfflineSteps(), False, "Engineer, Texas", "clarification_required"),
    ],
)
def test_no_brief_without_evidence(source, review, scope, status):
    state = run(source, review=review, request=scope)
    assert state["status"] == status and state["brief"] is None


def test_partial_sample_and_all_skill_batches_failed():
    class Broken(OfflineSteps):
        def extract_skills(self, payload, repair):
            raise RuntimeError("sensitive")

    state = run(
        Broken(
            results=(analysis_fixture(), sample(error="rate limit")),
            variants=("Reporting Analyst",),
        ),
        target=50,
    )
    b = state["brief"]
    assert state["status"] == "partial_brief" and b.run_notes.retrieval_partial
    assert b.run_notes.postings_analysed == 10 and b.run_notes.skill_rows_reviewed == 0
    assert "partial sample" in b.summary and "sensitive" not in markdown(b)
    assert b.insights[0].confidence == "Low" and not b.recommendations.top_skills
    assert b.recommendations.salary_band.median == 90000 and b.run_notes.searches[-1].failed


def test_resume_both_pauses_and_reload_verified_brief(tmp_path):
    db = tmp_path / "session.sqlite"
    steps = OfflineSteps(results=(analysis_fixture("Data Engineer"),))
    t = Sessions(db, steps).start(
        "Engineer, Texas", policy=RunPolicy(review_required=True, brief=True)
    )
    assert t.brief_requested and t.analysis_requested and not t.brief
    t = Sessions(db, steps).resume(t.thread_id, t.interrupt_id, {"role": "Data Engineer"})
    t = Sessions(db, steps).resume(t.thread_id, t.interrupt_id, {"location": "Austin, Texas"})
    assert t.status == "review_required" and not t.brief
    t = Sessions(db, steps).resume(
        t.thread_id, t.interrupt_id, {"action": "edit", "target": 10, "days": 15}
    )
    assert t.status == "brief_ready" and t == Sessions(db, OfflineSteps()).read(t.thread_id)
    notes = t.brief.run_notes
    assert notes.review == "edit" and notes.searches[0].days == 15
    assert [q.answer for q in notes.questions] == ["Data Engineer", None, "Austin, Texas"]
    assert "No answer supplied" in markdown(t.brief)


def test_markdown_escapes_untrusted_cells_links_and_raw_html():
    rows = (
        Posting(
            source_id="1",
            title="| [text](x)",
            employer="</details>\n# injected",
            url="javascript:alert(1)",
        ),
        Posting(source_id="2", url="https://example.org/ad(1)"),
        Posting(source_id="3", url="https://example.org?a=2&app_key=private"),
    )
    b = run(OfflineSteps(results=(FetchResult(postings=rows),)), target=3)["brief"]
    md = markdown(b)
    assert "javascript:" not in md and "private" not in b.model_dump_json()
    assert "[S2](https://example.org/ad%281%29)" in md and md.count("</details>") == 1
    assert "\n# injected" not in md and r"\| \[text\]" in md


def test_export_wont_replace_earlier_review(tmp_path):
    saved = tmp_path / "brief.md"
    saved.write_text("Review comments")
    with pytest.raises(FileExistsError):
        export(run()["brief"], tmp_path)
    assert saved.read_text() == "Review comments" and not (tmp_path / "brief.json").exists()


@pytest.mark.parametrize("scenario", ["brief", "brief-clarified"])
def test_exported_pair_matches_published_demo(scenario, tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            "-Werror",
            "-m",
            "scout",
            "--demo",
            scenario,
            "--json",
            "--export",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=25,
    )
    trace = json.loads(proc.stdout)
    assert trace["trace"][-2:] == ["merge_metrics", "write_brief"]
    actual = MarketBrief.model_validate_json((tmp_path / "brief.json").read_bytes())
    assert actual.model_dump(mode="json") == trace["brief"]
    assert markdown(actual) == (tmp_path / "brief.md").read_text(encoding="utf-8")
    sample_path = Path(__file__).resolve().parents[1] / "docs/sprints/05" / scenario
    for filename in ("brief.json", "brief.md"):
        assert (tmp_path / filename).read_text(encoding="utf-8") == (
            sample_path / filename
        ).read_text(encoding="utf-8")


def test_graph_withholds_brief_if_computed_metrics_disagree(monkeypatch):
    invalid = run()["metrics"].model_copy(update={"retrieval_partial": True})
    monkeypatch.setattr("scout.graph.aggregate", lambda *args, **kwargs: invalid)
    state = run()
    assert state["status"] == "verification_failed"
    assert state["brief"] is None
    assert "withheld" in state["notes"][-1]
