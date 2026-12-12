"""Replay the Sprint 0 contract through real LangGraph conditional edges."""

import csv
from collections import Counter
from itertools import pairwise
from pathlib import Path

import pytest

from scout.__main__ import AMBIGUOUS, CLEAR, Demo, run_demo
from scout.offline import OfflineSteps, sample
from scout.state import PlanReview, ReplySet, RunPolicy

MATRIX = Path(__file__).resolve().parents[1] / "docs/sprints/00/Sprint_0_Routing_Cases.csv"
with MATRIX.open(encoding="utf-8", newline="") as file:
    CASES = list(csv.DictReader(file))


def test_complete_matrix():
    assert Counter(row["decision"] for row in CASES) == {
        "clarity": 6,
        "review": 5,
        "evidence": 36,
    }
    assert len({row["case_id"] for row in CASES}) == 47
    choices = {
        tuple(
            value
            for key, value in row.items()
            if key not in {"case_id", "reason", "expected_route"}
        )
        for row in CASES
    }
    assert len(choices) == 47


def clarity_case(row):
    n = int(row["answers_received"])
    clear = row["request_clear"] == "yes"
    request = CLEAR if clear and not n else AMBIGUOUS
    replies = [ReplySet() for _ in range(n)]
    if clear and n:
        replies[-1] = ReplySet(role="Software Engineer", location="Austin, Texas")
    steps = OfflineSteps(replies=tuple(replies), results=(sample(),))
    return Demo(request, steps), "scope", n


def review_case(row):
    review = {
        "disabled": None,
        "approve": PlanReview(action="approve"),
        "valid_edit": PlanReview(action="edit", target=3),
        "cancel": PlanReview(action="cancel"),
        "invalid_edit": PlanReview(action="edit", target=-1),
    }[row["plan_review"]]
    steps = OfflineSteps(decision=review, results=(sample(1, 2, 3),))
    return Demo(CLEAR, steps, RunPolicy(review_required=review is not None)), "review_plan", 0


def evidence_case(row):
    index = int(row["round_index"])
    count = {"zero": 0, "below_target": 49, "at_or_above_target": 50}[row["unique_relevant"]]
    error = "Simulated failure" if row["acquisition"] == "error" else None
    unused = row["unused_expansion"] == "yes"
    # Drive earlier rounds with empty results. A spare query at index 2 tests the hard cap.
    variants = ("Analytics Specialist", "BI Analyst", "Reporting Analyst")[
        : index + int(unused)
    ]
    results = (sample(),) * index + (sample(*range(count), error=error), sample())
    return Demo(CLEAR, OfflineSteps(variants=variants, results=results)), "fetch", index


@pytest.mark.parametrize("row", CASES, ids=[row["case_id"] for row in CASES])
def test_routing_case(row):
    scenario = {"clarity": clarity_case, "review": review_case, "evidence": evidence_case}
    demo, source, occurrence = scenario[row["decision"]](row)
    report = run_demo(demo)
    # Read the node actually executed after the decision. Do not call a router as an oracle.
    successors = [following for node, following in pairwise(report.trace) if node == source]
    assert successors[occurrence] == row["expected_route"], (row["reason"], report.trace)
    assert len(report.searches) <= 3
    assert len(report.scripted_replies) <= 2
