"""Compile the workflow independently of the provider or user interface."""

from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from .human import parse_answers, parse_review
from .routing import (
    MAX_EXPANSIONS,
    after_ask,
    after_fetch,
    after_review,
    after_scope,
    next_query,
)
from .state import (
    Attempt,
    FetchResult,
    HiringRequest,
    JobsQuery,
    PlanReview,
    Question,
    ReplySet,
    RunPolicy,
    ScoutInput,
    ScoutState,
    SearchPlan,
    Status,
    initial_state,
)

type Update = dict[str, object]
type Workflow = CompiledStateGraph[ScoutState, None, ScoutInput, ScoutState]


class Steps(Protocol):
    """Each adapter supplies data. It cannot select a destination node."""

    def interpret(self, raw: str, answers: tuple[ReplySet, ...]) -> HiringRequest: ...
    def answer(self, questions: tuple[Question, ...], index: int) -> ReplySet | None: ...
    def queries(self, request: HiringRequest, days: int) -> tuple[JobsQuery, ...]: ...
    def review(self, plan: SearchPlan) -> PlanReview | None: ...
    def fetch(self, query: JobsQuery, index: int) -> FetchResult: ...


@dataclass(frozen=True)
class Finish:
    """Finish a run without emitting a synthetic market brief."""

    status: Status
    message: str

    def __call__(self, state: ScoutState) -> Update:
        return {"status": self.status, "notes": [*state["notes"], self.message]}


def build_graph(
    steps: Steps,
    policy: RunPolicy | None = None,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Workflow:
    """With a checkpointer, both forms use real interrupts. Demos keep scripted input."""
    run_policy = policy or RunPolicy()

    def intake(state: ScoutInput) -> ScoutState:
        return initial_state(state, run_policy)

    def scope(state: ScoutState) -> Update:
        request = steps.interpret(state["raw_request"], tuple(state["answers"]))
        questions = []
        if not request.role:
            questions.append(
                Question(field="role", prompt="Which role or discipline do you mean?")
            )
        if not request.location:
            questions.append(
                Question(field="location", prompt="Which city or wider area should we search?")
            )
        return {"request": request, "questions": questions}

    def ask(state: ScoutState) -> Update:
        reply: ReplySet | None
        if checkpointer is not None:
            # The paused node replays on resume. Scope already prepared the questions.
            payload = interrupt(
                {
                    "kind": "clarify",
                    "questions": [q.model_dump() for q in state["questions"]],
                }
            )
            reply = parse_answers(state["questions"], payload)
        else:
            reply = steps.answer(tuple(state["questions"]), len(state["answers"]))
            if reply is None:
                return {"status": "clarification_required"}
        return {"answers": [*state["answers"], reply]}

    def plan(state: ScoutState) -> Update:
        settings = state["policy"]
        queries = steps.queries(state["request"], settings.window_days)
        return {"plan": SearchPlan(queries=queries, target=settings.target)}

    def review_plan(state: ScoutState) -> Update:
        review: PlanReview | None
        if not state["policy"].review_required:
            return {"review": None}
        current = state["plan"]
        if current is None:
            raise ValueError("Cannot review a missing plan")
        if checkpointer is not None:
            payload = interrupt({"kind": "review", "plan": current.model_dump(mode="json")})
            review = parse_review(payload)
        else:
            review = steps.review(current)
        if review and review.action == "edit" and review.valid():
            return {"review": review, "plan": review.apply(current)}
        return {"review": review}

    def choose_query(state: ScoutState) -> Update:
        query = next_query(state)
        if query is None:
            raise ValueError("Cannot fetch without an unused query")
        return {"query": query}

    def fetch(state: ScoutState) -> Update:
        query = state["query"]
        if query is None:
            raise ValueError("Fetch requires a query")
        result = steps.fetch(query, state["round_index"])
        postings = state["postings"].copy()
        for record in result.postings:
            postings.setdefault(record.source_id, record)
        attempt = Attempt(
            query=query,
            received=len(result.postings),
            added=len(postings) - len(state["postings"]),
            error=result.error,
        )
        notes = state["notes"]
        if result.error:
            notes = [*notes, f"Search {len(state['attempts']) + 1} failed. {result.error}"]
        return {"attempts": [*state["attempts"], attempt], "postings": postings, "notes": notes}

    def broaden(state: ScoutState) -> Update:
        # Only this node advances the round. Keep postings from earlier searches.
        return {"round_index": state["round_index"] + 1, "query": None}

    def partial(state: ScoutState) -> Update:
        if state["attempts"][-1].error:
            message = "Kept the available records after a source failure."
        elif state["round_index"] >= MAX_EXPANSIONS:
            message = "Reached the search limit before meeting the target."
        else:
            message = "No unused query remains and the sample is below target."
        return {"status": "partial_evidence", "notes": [*state["notes"], message]}

    builder = StateGraph(ScoutState, input_schema=ScoutInput)
    builder.add_node("intake", intake, input_schema=ScoutInput)
    builder.add_node("scope", scope)
    builder.add_node("ask", ask)
    builder.add_node("plan", plan)
    builder.add_node("review_plan", review_plan)
    builder.add_node("choose_query", choose_query)
    builder.add_node("fetch", fetch)
    builder.add_node("broaden", broaden)

    builder.add_edge(START, "intake")
    builder.add_edge("intake", "scope")
    builder.add_conditional_edges("scope", after_scope)
    builder.add_conditional_edges("ask", after_ask, {"scope": "scope", "stop": END})
    builder.add_edge("plan", "review_plan")
    builder.add_conditional_edges("review_plan", after_review)
    builder.add_edge("choose_query", "fetch")
    builder.add_conditional_edges("fetch", after_fetch)
    builder.add_edge("broaden", "choose_query")

    # The two analysis destinations are handoffs only until Sprint 4.
    exits = {
        "needs_input": Finish("needs_input", "Resolve the request or plan before searching."),
        "cancelled": Finish("cancelled", "The plan was cancelled before fetching."),
        "source_failed": Finish("source_failed", "The source failed without usable evidence."),
        "no_results": Finish("no_results", "No matches in the permitted searches."),
        "analyse": Finish("ready_for_analysis", "Target met. Analysis is pending."),
    }
    for name, node in exits.items():
        builder.add_node(name, node)
        builder.add_edge(name, END)
    builder.add_node("analyse_partial", partial)
    builder.add_edge("analyse_partial", END)
    return builder.compile(checkpointer=checkpointer)
