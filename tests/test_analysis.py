"""Exercise the real graph fan-out, fan-in, error routing and evidence links."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Lock

import pytest

from scout.graph import build_graph
from scout.metrics import aggregate, demand
from scout.offline import OfflineSteps, analysis_fixture, sample
from scout.sessions import Sessions
from scout.skills import MAX_BYTES, encode, extract, partition
from scout.state import BatchResult, FetchResult, PlanReview, Posting, RunPolicy, merge_batches

REQUEST = "Data Analyst, Austin, Texas"
NOW = datetime(2026, 7, 1, 12, tzinfo=UTC)


def run(steps, target=1, review=False):
    policy = RunPolicy(target=target, review_required=review, analyse=True)
    return build_graph(steps, policy).invoke({"raw_request": REQUEST})


def ad(i, desc="SQL", **fields):
    return Posting(source_id=f"test:{i:03}", description=desc, **fields)


def test_demand_denominators_and_stable_employer_ranking():
    sample_ads = [
        ad(1, employer="Example Co", posted_at=(NOW - timedelta(days=7)).isoformat()),
        ad(2, employer="example   CO", posted_at=NOW.isoformat()),
        ad(3, employer="Alpha", posted_at="2026-06-24T17:29:59+05:30"),
        ad(4, employer="Confidential", posted_at="invalid"),
        ad(5, posted_at="2026-07-01T12:00:01Z"),
        ad(6, employer="Beta", posted_at="2026-07-01"),
    ]
    d = demand(sample_ads, NOW)
    assert d.count == 6 and d.recent_pct == 66.67
    assert d.recent_ids == ["test:001", "test:002"] and len(d.dated_ids) == 3
    assert [(f.name, f.count) for f in d.employers] == [
        ("Example Co", 2),
        ("Alpha", 1),
        ("Beta", 1),
    ]
    assert d.employers[0].posting_ids == d.recent_ids
    assert d.unidentified_employer_ids == ["test:004", "test:005"]
    assert demand(sample_ads, None).recent_pct is None


@pytest.mark.parametrize(
    "count,sizes", [(1, [1]), (40, [40]), (41, [40, 1]), (200, [40] * 5), (201, [40] * 5 + [1])]
)
def test_batch_boundaries(count, sizes):
    chunks = partition(ad(i) for i in range(count))
    assert [len(c["ids"]) for c in chunks] == sizes
    assert len({key for c in chunks for key in c["ids"]}) == count


def test_unicode_budget_and_truncation_are_explicit():
    chunks = partition(ad(i, "🚀" * 4000) for i in range(40))
    assert len(chunks) > 1 and sum(len(c["ids"]) for c in chunks) == 40
    for chunk in chunks:
        assert len(encode(chunk["excerpts"]).encode()) <= MAX_BYTES
        assert chunk["truncated"] == chunk["ids"]


def test_large_sample_parallel_fan_in_global_statistics_and_duplicate_id():
    # A two-worker rendezvous proves Send actually schedules overlapping work.
    rendezvous = Barrier(2, timeout=8)
    lock = Lock()
    active = peak = started = 0

    class Overlap(OfflineSteps):
        def extract_skills(self, payload, repair):
            nonlocal started, active, peak
            with lock:
                active += 1
                started += 1
                peak = max(peak, active)
                wait = started <= 2
            try:
                if wait:
                    rendezvous.wait()
                return super().extract_skills(payload, repair)
            finally:
                with lock:
                    active -= 1

    ads = [
        ad(
            i,
            "SQL, SQL, Postgres, PostgreSQL",
            salary_min=50_000 + i * 100,
            salary_max=50_000 + i * 100,
            salary_currency="USD",
            salary_period="annual",
            salary_is_predicted=False,
        )
        for i in range(201)
    ]
    state = run(Overlap(results=(FetchResult(postings=(*ads, ads[0])),)))
    assert state["status"] == "analysed" and peak == 2 and started == 6
    assert [len(b.posting_ids) for b in state["batches"].values()] == [40] * 5 + [1]
    metrics = state["metrics"]
    assert metrics.demand.count == 201
    assert [(f.name, f.count) for f in metrics.skills.ranking] == [
        ("PostgreSQL", 201),
        ("SQL", 201),
    ]
    assert (metrics.pay.p25, metrics.pay.median, metrics.pay.p75) == (55_000, 60_000, 65_000)
    assert all(len(set(f.posting_ids)) == 201 for f in metrics.skills.ranking)


def test_skill_excerpts_and_word_boundaries_are_checked_per_ad():
    rows = partition(
        [
            ad(1, "C++, MySQL, Postgres, PostgreSQL, PowerBI, Power BI", title="Python dev"),
            ad(2, "SQL, Tableau"),
        ]
    )[0]

    def fake(payload, repair):
        assert "test:001" not in payload
        return {
            "rows": [
                {"row": 1, "skills": ["SQL", "Python"]},
                {
                    "row": 0,
                    "skills": [
                        "C",
                        "C++",
                        "SQL",
                        "Postgres",
                        "PostgreSQL",
                        "PowerBI",
                        "Power BI",
                        "Python",
                        "Kotlin",
                    ],
                },
            ]
        }

    batch = extract(rows, fake)
    assert batch.rejected == 4 and not batch.error
    assert [m.quote for m in batch.matches] == ["C++", "Postgres", "PowerBI", "Python", "SQL"]
    assert batch.matches[3].field == "title" and batch.matches[4].source_id == "test:002"
    for m in batch.matches:
        original = rows["excerpts"][rows["ids"].index(m.source_id)][m.field]
        assert original[m.start : m.start + len(m.quote)] == m.quote


@pytest.mark.parametrize(
    "bad",
    [
        {"rows": []},
        {"rows": [{"row": 0, "skills": []}, {"row": 0, "skills": []}]},
        {"rows": [{"row": 1, "skills": ["SQL"]}]},
        {"rows": [{"row": True, "skills": []}]},
        {"rows": [{"row": 0, "skills": ["x"] * 21}]},
        {"rows": [{"row": 0, "skills": [], "leak": "invalid"}]},
        "free text",
        None,
    ],
)
def test_repair_is_bounded_and_missing_rows_cannot_disappear(bad):
    work = partition([ad(1)])[0]
    failed = extract(work, lambda *_: bad)
    assert failed.error == "invalid_output" and failed.attempts == 2 and not failed.matches
    fixed = extract(
        work,
        lambda _payload, repair: {"rows": [{"row": 0, "skills": ["SQL"]}]} if repair else bad,
    )
    assert fixed.attempts == 2 and fixed.matches[0].quote == "SQL"


def test_failed_batch_preserves_all_salary_and_demand_without_leaking_errors():
    class Failure(OfflineSteps):
        def extract_skills(self, payload, repair):
            if len(json.loads(payload)) == 1:
                raise RuntimeError("private-key")
            return super().extract_skills(payload, repair)

    ads = [
        ad(
            i,
            salary_min=90_000,
            salary_max=100_000,
            salary_currency="USD",
            salary_period="annual",
            salary_is_predicted=False,
        )
        for i in range(41)
    ]
    state = run(Failure(results=(FetchResult(postings=tuple(ads)),)))
    m = state["metrics"]
    assert state["status"] == "partial_analysis" and not m.retrieval_partial
    assert m.demand.count == len(m.pay.comparable_ids) == 41
    assert m.skills.failed_ids == ["test:040"] and m.skills.coverage_pct == 97.56
    assert m.skills.ranking[0].count == 40 and "private-key" not in str(state)
    assert state["batches"]["batch-0002"].attempts == 1


def test_extraction_failure_cannot_erase_previous_search_results():
    class Malformed(OfflineSteps):
        def extract_skills(self, payload, repair):
            return {"rows": []}

    state = run(
        Malformed(
            results=(analysis_fixture(), sample(error="Timeout")),
            variants=("Analytics Specialist",),
        ),
        target=50,
    )
    assert state["status"] == "partial_analysis" and state["metrics"].retrieval_partial
    assert state["metrics"].skills.coverage_pct == 0
    assert not state["metrics"].skills.ranking and state["metrics"].pay.median == 90_000
    assert len(state["attempts"]) == 2 and "Timeout" in str(state["notes"])


@pytest.mark.parametrize(
    "steps,review,status",
    [
        (OfflineSteps(results=(sample(),)), False, "no_results"),
        (OfflineSteps(results=(sample(error="Denied"),)), False, "source_failed"),
        (OfflineSteps(decision=PlanReview(action="cancel")), True, "cancelled"),
    ],
)
def test_no_analysis_without_evidence(steps, review, status):
    state = run(steps, review=review)
    assert state["status"] == status and state["metrics"] is None and not state["batches"]


def test_review_pause_and_sql_replay(tmp_path):
    database = tmp_path / "thread.sqlite"
    steps = OfflineSteps(results=(analysis_fixture(),))
    policy = RunPolicy(review_required=True, analyse=True)
    start = Sessions(database, steps).start(REQUEST, policy=policy)
    assert start.analysis_requested and not start.batches and not start.metrics
    result = Sessions(database, steps).resume(
        start.thread_id, start.interrupt_id, {"action": "approve"}
    )
    assert result.status == "partial_analysis" and result.metrics.retrieval_partial
    assert result.metrics.skills.ranking[0].count == 7
    assert result == Sessions(database, OfflineSteps()).read(start.thread_id)


def test_reducer_idempotent_and_detects_conflicting_replays():
    original = BatchResult(posting_ids=["a"], attempts=1, matches=[], truncated_ids=[])
    batch = {"a": original}
    assert merge_batches(batch, batch) == batch
    with pytest.raises(ValueError, match="Conflicting"):
        merge_batches(batch, {"a": original.model_copy(update={"posting_ids": ["b"]})})
    for batches in ({}, {"a": original, "b": original}):
        with pytest.raises(ValueError, match="exactly one"):
            aggregate(
                {"a": Posting(source_id="a")}, batches, currency="USD", as_of=NOW, partial=False
            )


def test_demo_matches_published_evidence():
    result = subprocess.run(
        [sys.executable, "-Werror", "-m", "scout", "--demo", "analysis", "--json"],
        text=True,
        check=True,
        capture_output=True,
        timeout=30,
    )
    trace = json.loads(result.stdout)
    assert trace["mode"] == "offline_fixture" and trace["trace"].count("merge_metrics") == 1
    expected = Path(__file__).resolve().parents[1] / "docs/sprints/04/trace.json"
    assert trace == json.loads(expected.read_text(encoding="utf-8"))


def test_reject_tampered_extraction_at_merge():
    listing = ad(1, "SQL")
    batch = extract(
        partition([listing])[0], lambda *_: {"rows": [{"row": 0, "skills": ["SQL"]}]}
    )
    forged = batch.matches[0].model_copy(update={"skill": "JavaScript"})
    with pytest.raises(ValueError, match="Unverifiable"):
        aggregate(
            {listing.source_id: listing},
            {"b": batch.model_copy(update={"matches": [forged]})},
            currency="USD",
            as_of=NOW,
            partial=False,
        )


def test_live_check_outputs_only_aggregates(capsys):
    from scripts.check_live_analysis import report

    state = run(OfflineSteps(results=(analysis_fixture(),)))
    assert report(state)
    text = capsys.readouterr().out
    assert "Verified mentions SQL 7" in text and "Sample 10" in text
    assert "fixture:" not in text and "Sample Labs" not in text and "Postgres" not in text
    assert not report(run(OfflineSteps(results=(sample(),))))
