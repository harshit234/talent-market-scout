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
    if review is None:
        return "needs_input"
    if review.action == "cancel":
        return "cancelled"
    if review.action == "edit" and (review.target is None or review.target <= 0):
        return "needs_input"
    return "choose_query"


def next_query(state: ScoutState) -> JobsQuery | None:
    """Skip repeated queries, including those differing only in case or whitespace."""
    plan = state["plan"]
    if plan is None:
        raise ValueError("Query selection requires a validated plan")

    def key(q: JobsQuery) -> tuple[str, str, int]:
        return (
            " ".join(q.title.casefold().split()),
            " ".join(q.location.casefold().split()),
            q.days,
        )

    used = {key(a.query) for a in state["attempts"]}
    return next((q for q in plan.queries if key(q) not in used), None)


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
    if state["round_index"] < MAX_EXPANSIONS and next_query(state) is not None:
        return "broaden"
    return "analyse_partial" if count else "no_results"
