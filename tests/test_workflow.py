"""End-to-end checks for invariants that a single routing decision cannot cover."""

import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from scout.__main__ import AMBIGUOUS, CLEAR, demos, run_demo
from scout.graph import build_graph
from scout.offline import OfflineSteps, sample
from scout.state import JobsQuery, PlanReview, ReplySet, RunPolicy, ScoutState


def test_only_request_is_public_and_state_is_initialised():
    graph = build_graph(OfflineSteps())
    assert set(graph.get_input_jsonschema()["properties"]) == {"raw_request"}
    state = graph.invoke({"raw_request": AMBIGUOUS, "round_index": 2, "postings": {"x": 1}})
    assert set(state) == set(ScoutState.__annotations__)
    assert len(state) == 16
    assert state["round_index"] == 0
    assert state["postings"] == {}
    assert state["metrics"] is state["brief"] is None
    assert not state["batches"]


@pytest.mark.parametrize(
    ("raw", "fields"),
    [
        ("", ["role", "location"]),
        ("Engineer, Texas", ["role", "location"]),
        ("Engineer, Austin", ["role"]),
        ("Data Analyst", ["location"]),
    ],
)
def test_missing_scope_stops_without_search(raw, fields):
    state = build_graph(OfflineSteps()).invoke({"raw_request": raw})
    assert state["status"] == "clarification_required"
    assert [q.field for q in state["questions"]] == fields
    assert state["plan"] is None and not state["attempts"]


def test_two_complementary_answers_resolve_scope():
    steps = OfflineSteps(
        replies=(ReplySet(role="Software Engineer"), ReplySet(location="Austin, Texas")),
        results=(sample(1),),
    )
    state = build_graph(steps).invoke({"raw_request": AMBIGUOUS})
    assert state["raw_request"] == AMBIGUOUS
    assert state["query"] == JobsQuery(
        title="Software Engineer", location="Austin, Texas", days=30
    )
    assert len(state["answers"]) == 2 and not state["questions"]


def test_vague_answers_cannot_loop_or_guess():
    report = run_demo(demos()["vague"])
    assert report.trace.count("ask") == 2 and len(report.questions) == 2
    assert report.status == "needs_input" and not report.searches


@pytest.mark.parametrize(
    "review",
    [
        None,
        PlanReview(action="cancel"),
        PlanReview(action="edit"),
        PlanReview(action="edit", target=0),
    ],
)
def test_review_cannot_be_bypassed(review):
    graph = build_graph(OfflineSteps(decision=review), RunPolicy(review_required=True))
    state = graph.invoke({"raw_request": CLEAR})
    assert state["status"] == (
        "cancelled" if review and review.action == "cancel" else "needs_input"
    )
    assert state["attempts"] == []


def test_review_edit_changes_stop_condition_without_mutating_policy():
    policy = RunPolicy(review_required=True)
    steps = OfflineSteps(
        decision=PlanReview(action="edit", target=2),
        variants=("Reporting Analyst",),
        results=(sample(1, 2),),
    )
    state = build_graph(steps, policy).invoke({"raw_request": CLEAR})
    assert state["plan"].target == 2 and policy.target == 50
    assert state["status"] == "ready_for_analysis" and len(state["attempts"]) == 1


def test_sparse_rounds_accumulate_distinct_ids():
    report = run_demo(demos()["sparse"])
    assert [a.received for a in report.searches] == [4, 3, 2]
    assert [a.added for a in report.searches] == [4, 2, 1]
    assert [a.query.days for a in report.searches] == [30, 30, 60]
    assert report.unique_fixture_ids == 7 and report.status == "partial_evidence"


def test_query_normalisation_and_duplicate_ids_do_not_inflate_count():
    steps = OfflineSteps(
        variants=(" DATA    analyst ", "BI Analyst", "bi analyst"),
        results=(sample(1, 1), sample(1, 2, 2)),
    )
    state = build_graph(steps, RunPolicy(target=3)).invoke({"raw_request": CLEAR})
    assert [a.query.title for a in state["attempts"]] == ["Data Analyst", "BI Analyst"]
    assert len(state["postings"]) == 2 and state["status"] == "partial_evidence"


def test_target_uses_cumulative_evidence_and_stops_early():
    steps = OfflineSteps(
        variants=("BI Analyst", "Reporting Analyst"),
        results=(sample(1, 2), sample(2, 3, 4)),
    )
    state = build_graph(steps, RunPolicy(target=4)).invoke({"raw_request": CLEAR})
    assert state["status"] == "ready_for_analysis"
    assert len(state["attempts"]) == 2 and state["round_index"] == 1


def test_later_failure_keeps_previous_ids_and_does_not_broaden_again():
    steps = OfflineSteps(
        variants=("BI Analyst", "Reporting Analyst"),
        results=(sample(1, 2), sample(error="Simulated timeout")),
    )
    state = build_graph(steps).invoke({"raw_request": CLEAR})
    assert "timeout" in state["notes"][0]
    assert state["round_index"] == 1 and state["status"] == "partial_evidence"
    assert len(state["postings"]) == 2


def test_large_sample_is_preserved_for_later_batch_analysis():
    state = build_graph(OfflineSteps(results=(sample(*range(201)),))).invoke(
        {"raw_request": CLEAR}
    )
    assert len(state["postings"]) == 201 and state["status"] == "ready_for_analysis"
    assert not state["batches"] and state["brief"] is None


def test_reusing_graph_does_not_leak_samples_or_change_results():
    graph = build_graph(OfflineSteps(results=(sample(1),)))
    first = graph.invoke({"raw_request": CLEAR})
    other = graph.invoke({"raw_request": AMBIGUOUS})
    assert not other["postings"] and not other["attempts"]
    assert graph.invoke({"raw_request": CLEAR}) == first


@pytest.mark.parametrize("target", [0, -1, True, "50"])
def test_invalid_targets_are_rejected(target):
    with pytest.raises(ValidationError):
        RunPolicy(target=target)


def test_cli_json_is_labelled_and_machine_readable():
    result = subprocess.run(
        [sys.executable, "-m", "scout", "--demo", "sparse", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    assert report["mode"] == "offline_fixture"
    assert report["trace"].count("broaden") == 2
    assert report["unique_fixture_ids"] == 7


@pytest.mark.parametrize("payload", [{}, {"raw_request": None}, {"raw_request": 42}])
def test_invalid_request_is_rejected_at_intake(payload):
    with pytest.raises(ValidationError, match="raw_request"):
        build_graph(OfflineSteps()).invoke(payload)
