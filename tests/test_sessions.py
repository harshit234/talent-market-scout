"""Exercise real LangGraph interrupts, resumes and SQLite round trips."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from scout.__main__ import AMBIGUOUS, CLEAR
from scout.graph import build_graph
from scout.offline import OfflineSteps, sample
from scout.sessions import SessionError, Sessions
from scout.state import JobsQuery, RunPolicy

REVIEW = RunPolicy(review_required=True)
ANSWER = {"role": "Software Engineer", "location": "Austin, Texas"}


@pytest.fixture
def sessions(tmp_path):
    return Sessions(
        tmp_path / "sessions.sqlite",
        OfflineSteps(results=(sample(1, 2), sample(2, 3)), extend_window=True),
    )


def test_native_interrupts_stop_before_search_and_do_not_replay_prior_nodes():
    steps = Mock(wraps=OfflineSteps(results=(sample(1),)))
    graph = build_graph(steps, REVIEW, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "demo"}}
    first = graph.invoke({"raw_request": AMBIGUOUS}, config)
    (clarify,) = first["__interrupt__"]
    assert clarify.value["kind"] == "clarify"
    assert [q["field"] for q in clarify.value["questions"]] == ["role", "location"]
    assert graph.get_state(config).next == ("ask",)
    steps.queries.assert_not_called()
    steps.fetch.assert_not_called()

    second = graph.invoke(Command(resume={clarify.id: ANSWER}), config)
    (review,) = second["__interrupt__"]
    assert review.id != clarify.id
    assert review.value["kind"] == "review"
    assert review.value["plan"]["queries"][0]["location"] == "Austin, Texas"
    assert graph.get_state(config).next == ("review_plan",)
    steps.fetch.assert_not_called()

    graph.invoke(Command(resume={review.id: {"action": "approve"}}), config)
    assert not graph.get_state(config).interrupts
    assert steps.interpret.call_count == 2
    steps.queries.assert_called_once()
    steps.fetch.assert_called_once()
    steps.answer.assert_not_called()
    steps.review.assert_not_called()


def test_clear_request_skips_both_pauses_by_default(sessions):
    turn = sessions.start(CLEAR)
    assert turn.interrupt_id is None and not turn.answers
    assert len(turn.searches) == 2 and turn.unique_records == 3


def test_partial_replies_survive_restart_and_plan_edit_restricts_every_query(sessions):
    first = sessions.start(AMBIGUOUS, policy=REVIEW)
    second = sessions.resume(first.thread_id, first.interrupt_id, {"role": ANSWER["role"]})
    assert [q.field for q in second.questions] == ["location"]
    reopened = Sessions(sessions.database, sessions.steps)
    assert reopened.read(first.thread_id) == second
    review = reopened.resume(
        first.thread_id, second.interrupt_id, {"location": ANSWER["location"]}
    )
    assert review.status == "review_required" and not review.searches
    assert [q.days for q in review.plan.queries] == [30, 60]
    assert [q.field for q in review.answers[0].asked] == ["role", "location"]
    assert [q.field for q in review.answers[1].asked] == ["location"]
    assert review.answers[0].role == ANSWER["role"]
    assert review.answers[1].location == ANSWER["location"]

    final = sessions.resume(
        first.thread_id,
        review.interrupt_id,
        {"action": "edit", "target": 10, "days": 14},
    )
    assert final.plan.target == 10
    assert final.plan.queries == (
        JobsQuery(title="Software Engineer", location="Austin, Texas", days=14),
    )
    assert len(final.searches) == 1 and final.searches[0].query == final.plan.queries[0]
    assert final.status == "partial_evidence"
    assert reopened.read(first.thread_id) == final


def test_target_only_edit_changes_stop_condition(sessions):
    review = sessions.start(CLEAR, policy=REVIEW)
    final = sessions.resume(
        review.thread_id, review.interrupt_id, {"action": "edit", "target": 2}
    )
    assert final.status == "ready_for_analysis"
    assert len(final.searches) == 1
    assert final.plan.queries == review.plan.queries


def test_days_only_edit_keeps_target_and_scope(tmp_path):
    steps = OfflineSteps(
        variants=("BI Analyst",),
        extend_window=True,
        results=(sample(1), sample(2)),
    )
    sessions = Sessions(tmp_path / "test.sqlite", steps)
    review = sessions.start(CLEAR, policy=REVIEW)
    final = sessions.resume(
        review.thread_id, review.interrupt_id, {"action": "edit", "days": 7}
    )
    assert final.plan.target == 50
    assert [(a.query.title, a.query.days) for a in final.searches] == [
        ("Data Analyst", 7),
        ("BI Analyst", 7),
    ]


def test_cancel_before_fetch_and_reject_replay(sessions):
    review = sessions.start(CLEAR, policy=REVIEW)
    cancelled = sessions.resume(review.thread_id, review.interrupt_id, {"action": "cancel"})
    assert cancelled.status == "cancelled" and not cancelled.searches
    with pytest.raises(SessionError, match="no pending"):
        sessions.resume(review.thread_id, review.interrupt_id, {"action": "approve"})
    assert sessions.read(review.thread_id) == cancelled


def test_vague_answers_exhaust_budget_without_guessing(sessions):
    turn = sessions.start(AMBIGUOUS, policy=REVIEW)
    for text in ["not sure", "any"]:
        turn = sessions.resume(turn.thread_id, turn.interrupt_id, {"role": text})
    assert turn.status == "needs_input" and turn.interrupt_id is None
    assert len(turn.answers) == 2
    assert not turn.searches and not turn.plan


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"asked": []},
        {"role": 42},
        {"role": "  "},
        {"action": "approve"},
        {"location": None},
        {"role": "Analyst", "round_index": 2},
    ],
)
def test_malformed_answers_do_not_consume_prompt(sessions, reply):
    turn = sessions.start(AMBIGUOUS)
    with pytest.raises(ValueError):
        sessions.resume(turn.thread_id, turn.interrupt_id, reply)
    assert sessions.read(turn.thread_id) == turn
    fixed = sessions.resume(turn.thread_id, turn.interrupt_id, ANSWER)
    assert len(fixed.answers) == 1 and fixed.searches


def test_answer_cannot_override_resolved_fields(sessions):
    turn = sessions.start("Engineer, Austin")
    with pytest.raises(ValueError):
        sessions.resume(turn.thread_id, turn.interrupt_id, {"location": "Dallas"})
    resolved = sessions.resume(turn.thread_id, turn.interrupt_id, {"role": "Civil Engineer"})
    assert resolved.request.location == "Austin"


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"action": "other"},
        {"action": "edit"},
        {"action": "edit", "days": 61},
        {"action": "edit", "days": 0},
        {"action": "edit", "target": -1},
        {"action": "edit", "target": True},
        {"action": "edit", "target": "10"},
        {"action": "edit", "location": "Paris"},
        {"action": "approve", "target": 10},
        {"action": "cancel", "days": 20},
    ],
)
def test_invalid_review_leaves_plan_pending(sessions, reply):
    turn = sessions.start(CLEAR, policy=REVIEW)
    with pytest.raises(ValueError):
        sessions.resume(turn.thread_id, turn.interrupt_id, reply)
    assert sessions.read(turn.thread_id) == turn
    assert not turn.searches


def test_threads_do_not_accept_each_others_responses(sessions):
    a = sessions.start(AMBIGUOUS)
    b = sessions.start(AMBIGUOUS)
    assert a.thread_id != b.thread_id and a.interrupt_id != b.interrupt_id
    with pytest.raises(SessionError, match="mismatched"):
        sessions.resume(a.thread_id, b.interrupt_id, ANSWER)
    assert sessions.read(a.thread_id) == a
    sessions.resume(a.thread_id, a.interrupt_id, ANSWER)
    assert sessions.read(b.thread_id) == b
    with pytest.raises(SessionError, match="Unknown thread"):
        sessions.read("missing")


def test_old_clarification_cannot_approve_new_plan(sessions):
    turn = sessions.start(AMBIGUOUS, policy=REVIEW)
    pending = sessions.resume(turn.thread_id, turn.interrupt_id, ANSWER)
    with pytest.raises(SessionError, match="Stale"):
        sessions.resume(turn.thread_id, turn.interrupt_id, {"action": "approve"})
    assert sessions.read(turn.thread_id) == pending


def test_concurrent_submissions_only_fetch_once(tmp_path):
    steps = Mock(wraps=OfflineSteps(results=(sample(1),)))
    database = tmp_path / "race.sqlite"
    review = Sessions(database, steps).start(CLEAR, policy=REVIEW)
    ready = Barrier(2, timeout=10)

    def approve():
        client = Sessions(database, steps)
        ready.wait()
        try:
            return client.resume(
                review.thread_id, review.interrupt_id, {"action": "approve"}
            ).status
        except SessionError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(approve) for _ in range(2)]
        assert sorted(f.result() for f in futures) == ["partial_evidence", "rejected"]
    steps.fetch.assert_called_once()
