"""Pure conditional edges. Only these rules decide what happens next."""

from typing import Literal

from .state import JobsQuery, ScoutState

MAX_REPLIES = 2
MAX_EXPANSIONS = 2


def after_scope(state: ScoutState) -> Literal["plan", "ask", "needs_input"]:
    if not state["questions"]:
        return "plan"
    return "ask" if len(state["answers"]) < MAX_REPLIES else "needs_input"


def after_ask(state: ScoutState) -> Literal["stop", "scope"]:
    return "stop" if state["status"] == "clarification_required" else "scope"


def after_review(state: ScoutState) -> Literal["choose_query", "cancelled", "needs_input"]:
    if not state["policy"].review_required:
        return "choose_query"
    review = state["review"]
    if review is None or not review.valid():
        return "needs_input"
    if review.action == "cancel":
        return "cancelled"
    return "choose_query"


def unused_queries(state: ScoutState) -> tuple[JobsQuery, ...]:
    """Skip repeated queries, including those differing only in case or whitespace."""
    plan = state["plan"]
    if plan is None:
        raise ValueError("Query selection requires a validated plan")

    used = {a.query.identity() for a in state["attempts"]}
    remaining = []
    for query in plan.queries:
        if query.identity() not in used:
            remaining.append(query)
            used.add(query.identity())
    return tuple(remaining)


def after_choice(state: ScoutState) -> Literal["fetch", "source_failed", "analyse_partial"]:
    if state["query"] is not None:
        return "fetch"
    return "analyse_partial" if state["postings"] else "source_failed"


def after_fetch(
    state: ScoutState,
) -> Literal["source_failed", "no_results", "broaden", "analyse", "analyse_partial"]:
    plan = state["plan"]
    if plan is None or not state["attempts"]:
        raise ValueError("Evidence routing requires a plan and a recorded search")

    count = len(state["postings"])
    # A provider can fail after returning some usable records, even at the target.
    if state["attempts"][-1].error is not None:
        return "analyse_partial" if count else "source_failed"
    if count >= plan.target:
        return "analyse"
    if state["round_index"] < MAX_EXPANSIONS and unused_queries(state):
        return "broaden"
    return "analyse_partial" if count else "no_results"
