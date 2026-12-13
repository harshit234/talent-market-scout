"""Sprint 7 regression cases for failure containment, evidence and large fan-in."""

import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from scout.graph import build_graph
from scout.metrics import aggregate
from scout.offline import OfflineSteps, analysis_fixture
from scout.pay import observation
from scout.render import markdown
from scout.report import MarketBrief
from scout.sessions import Sessions
from scout.skills import DESCRIPTION_LIMIT, extract, partition
from scout.state import BatchResult, FetchResult, Posting, RunPolicy, SkillMatch
from scripts.stress import CUTOFF, REQUEST, CheckedSteps, exercise, workload


def run(source, target=10):
    graph = build_graph(source, RunPolicy(brief=True, target=target))
    return graph.invoke(REQUEST)


@pytest.mark.parametrize(
    "size,long_text,batches",
    [
        (1, False, 1),
        (40, False, 1),
        (41, False, 2),
        (200, False, 5),
        (201, False, 6),
        (201, True, 34),
        (750, False, 19),
        (1000, False, 25),
    ],
)
def test_full_verified_roundtrip_with_duplicate_and_aliases(size, long_text, batches):
    data = workload(size, long_text=long_text)
    graph = build_graph(CheckedSteps(results=(data,)), RunPolicy(brief=True, target=size))
    report, count = exercise(graph, size)
    assert count == batches
    assert exercise(graph, size) == (report, count)
    if long_text:
        assert "Used shortened text" in report


def test_persistent_large_sample_reopens_without_providers(tmp_path):
    db = tmp_path / "test.sqlite"
    steps = CheckedSteps(results=(workload(1000),))
    first = Sessions(db, steps).start(
        REQUEST["raw_request"], policy=RunPolicy(target=1000, brief=True, review_required=True)
    )
    assert not first.searches
    finished = Sessions(db, steps).resume(
        first.thread_id, first.interrupt_id, {"action": "approve"}
    )
    restored = Sessions(db, OfflineSteps()).read(first.thread_id)
    assert restored == finished
    assert len(restored.batches) == 25 and len(restored.brief.sources) == 1000
    assert restored.brief.recommendations.salary_band.median == 99_950
    assert markdown(restored.brief) == markdown(finished.brief)


@pytest.mark.parametrize(
    "code,category",
    [(401, "authentication"), (403, "permission"), (404, "not_found"), (429, "rate_limit")],
)
def test_persistent_refusal_stops_queued_batches_and_skips_summariser(code, category):
    class Blocked(CheckedSteps):
        def market(self):
            return "us"

        def extract_skills(self, *args):
            error = RuntimeError("private failure text")
            error.code = code
            raise error

        def prioritise(self, payload):
            pytest.fail("Optional call after a provider refusal")

    state = run(Blocked(results=(workload(750),)), 750)
    batches = state["batches"].values()
    assert len(batches) == 19 and sum(b.attempts for b in batches) == 2
    assert all(b.failure_category == category for b in batches)
    assert state["status"] == "partial_brief"
    b = state["brief"]
    assert b.run_notes.summary_source == "fallback"
    assert b.run_notes.postings_analysed == 750 and b.run_notes.skill_rows_reviewed == 0
    assert b.recommendations.salary_band.median == 87_450
    assert not b.recommendations.top_skills
    assert "Skipped 17" in markdown(b) and "private" not in markdown(b)


def test_one_lane_throttled_keeps_verified_sibling_and_does_not_poison_next_run():
    class OneLane(CheckedSteps):
        blocked = True

        def extract_skills(self, payload, repair):
            if self.blocked and json.loads(payload)[0]["title"] == "Throttled":
                exc = RuntimeError("Quota perDay")
                exc.code = 429
                raise exc
            return super().extract_skills(payload, repair)

    data = workload(201)
    first = data.postings[0].model_copy(update={"title": "Throttled"})
    data = data.model_copy(update={"postings": (first, *data.postings[1:])})
    steps = OneLane(results=(data,))
    graph = build_graph(steps, RunPolicy(brief=True, target=201))
    failed = graph.invoke(REQUEST)
    assert failed["status"] == "partial_brief"
    assert failed["batches"]["batch-0001"].failure_category == "quota"
    assert failed["batches"]["batch-0003"].attempts == 0
    assert failed["brief"].run_notes.skill_rows_reviewed == 81
    assert len(failed["metrics"].skills.failed_ids) == 120
    steps.blocked = False
    recovered = graph.invoke(REQUEST)
    assert recovered["status"] == "brief_ready"
    assert recovered["brief"].run_notes.skill_rows_reviewed == 201


def test_bad_batch_is_local_after_one_repair():
    class Bad(CheckedSteps):
        def extract_skills(self, payload, repair):
            if json.loads(payload)[0]["title"] == "Bad":
                return {"rows": []}
            return super().extract_skills(payload, repair)

    data = workload(201)
    ad = data.postings[0].model_copy(update={"title": "Bad"})
    result = run(
        Bad(results=(data.model_copy(update={"postings": (ad, *data.postings[1:])}),)), 201
    )
    assert result["batches"]["batch-0001"].attempts == 2
    assert result["brief"].run_notes.skill_rows_reviewed == 161
    assert result["brief"].run_notes.postings_analysed == 201
    assert result["status"] == "partial_brief"


@pytest.mark.parametrize("first_page", [True, False])
def test_connection_failure_never_expands_or_discards_saved_pages(first_page):
    class Outage(OfflineSteps):
        def fetch(self, query, index, target, existing):
            if first_page or index > 0:
                raise TimeoutError("secret provider URL")
            return analysis_fixture()

    state = run(Outage(variants=("Analytics specialist", "Data specialist")), 50)
    assert state["status"] == ("source_failed" if first_page else "partial_brief")
    assert len(state["attempts"]) == (1 if first_page else 2)
    assert "secret provider URL" not in str(state)
    if first_page:
        assert state["brief"] is None
    else:
        assert len(state["brief"].sources) == 10


@pytest.mark.parametrize(
    "phrase,text,expected",
    [
        ("SQL", "No SQL required.", False),
        ("SQL", "SQL is not required", False),
        ("SQL", "No prior experience with SQL is required.", False),
        ("Python", "Python experience not necessary", False),
        ("SQL", "We use MySQL.", False),
        ("C", "Experience with C++", False),
        ("SQL", "No SQL required on day one. Later, SQL is essential.", True),
        ("SQL", "SQL and Python are required.", True),
        ("Python", "Python is needed. No SQL required.", True),
        ("SQL", " " * (DESCRIPTION_LIMIT - 3) + "SQLite", False),
    ],
)
def test_reject_unsupported_skill_mentions(phrase, text, expected):
    part = partition([Posting(source_id="1", description=text)])[0]
    batch = extract(part, lambda *_: {"rows": [{"row": 0, "skills": [phrase]}]})
    assert bool(batch.matches) == expected
    assert batch.rejected == int(not expected)


@pytest.mark.parametrize(
    "text,quote,start",
    [
        ("MySQL", "SQL", 2),
        ("SQL not needed", "SQL", 0),
        ("C++", "C", 0),
        (" " * DESCRIPTION_LIMIT + "SQL", "SQL", DESCRIPTION_LIMIT),
        ("", "", 0),
        ("SQL", "SQL", -1),
        ("SQL", "SQL", 10),
    ],
)
def test_forged_offset_or_partial_word_cannot_enter_merge(text, quote, start):
    ad = Posting(source_id="x", description=text)
    batch = BatchResult(
        posting_ids=["x"],
        attempts=1,
        truncated_ids=[],
        matches=[
            SkillMatch.model_construct(
                source_id="x", field="description", skill=quote, quote=quote, start=start
            )
        ],
    )
    with pytest.raises(ValueError, match="Unverifiable"):
        aggregate({"x": ad}, {"b": batch}, currency="USD", as_of=CUTOFF, partial=False)


def test_merge_failure_ends_without_a_report(monkeypatch):
    fake = Mock(side_effect=ValueError("private diagnostic"))
    monkeypatch.setattr("scout.graph.aggregate", fake)
    writer = Mock()
    monkeypatch.setattr("scout.graph.make_brief", writer)
    state = run(OfflineSteps(results=(analysis_fixture(),)))
    assert state["status"] == "verification_failed"
    assert state["brief"] is state["metrics"] is None
    assert "private diagnostic" not in str(state)
    writer.assert_not_called()


@pytest.mark.parametrize(
    "key",
    [
        "volume",
        "recency",
        "employer.1",
        "employer.2",
        "employer.3",
        "pay.disclosure",
        "pay.range",
        "skill.1",
        "skill.2",
        "skill.3",
    ],
)
def test_rewriting_both_finding_and_summary_cannot_create_new_claims(key):
    raw = run(OfflineSteps(results=(analysis_fixture(),)))["brief"].model_dump(mode="json")
    facts = {f["metric_id"]: f for f in raw["insights"]}
    facts[key]["finding"] = "Changed salary to USD 999,999"
    raw["summary"] = " ".join(facts[k]["finding"] for k in raw["summary_metric_ids"])
    with pytest.raises(ValidationError):
        MarketBrief.model_validate_json(json.dumps(raw))


@pytest.mark.parametrize(
    "field",
    [
        "guidance",
        "currency",
        "reason",
        "employer",
        "quote",
        "extra",
        "removed",
        "new_rank",
        "unreviewed",
        "search_total",
        "pay_exclusion",
        "coverage",
        "duplicate_skill",
    ],
)
def test_evidence_edits_are_rejected(field):
    raw = run(OfflineSteps(results=(analysis_fixture(),)))["brief"].model_dump(mode="json")
    rec = raw["recommendations"]
    notes = raw["run_notes"]
    source = raw["sources"][0]
    match field:
        case "guidance":
            rec["salary_guidance"] = "Pay USD 500,000."
        case "currency":
            rec["salary_band"]["currency"] = "GBP"
        case "reason":
            raw["hiring_outlook"]["reason"] = "We have thousands of applicants."
        case "employer":
            raw["insights"][2]["posting_ids"][0] = "fixture:02"
        case "quote":
            source["skill_quotes"]["SQL"] = "MySQL"
        case "extra":
            raw["insights"].append({**raw["insights"][0], "metric_id": "applicants"})
        case "removed":
            raw["insights"].pop()
        case "new_rank":
            rec["top_skills"].reverse()
            rec["skill_metric_ids"].reverse()
        case "unreviewed":
            source["skills_reviewed"] = False
            notes["skill_rows_reviewed"] -= 1
            notes["partial"] = True
        case "search_total":
            notes["searches"][0]["added"] += 1
        case "pay_exclusion":
            source["pay_exclusion"] = "predicted"
        case "coverage":
            notes["partial"] = True
        case "duplicate_skill":
            rec["top_skills"].append("SQL")
            rec["skill_metric_ids"].append("skill.1")
    with pytest.raises(ValidationError):
        MarketBrief.model_validate(raw)


def test_subcent_pay_does_not_break_the_rest_of_the_brief():
    tiny = Posting(
        source_id="tiny",
        salary_min=0.001,
        salary_max=0.002,
        salary_currency="USD",
        salary_period="annual",
        salary_is_predicted=False,
    )
    assert observation(tiny, "USD").exclusion == "invalid_range"
    state = run(OfflineSteps(results=(FetchResult(postings=(tiny,)),)), 1)
    assert state["status"] == "brief_ready" and not state["brief"].recommendations.salary_band
