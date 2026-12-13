"""Compile the workflow independently of the provider or user interface."""

from dataclasses import dataclass
from threading import BoundedSemaphore
from typing import Any, Protocol, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send, interrupt

from .brief import make_brief
from .evidence import timestamp
from .human import parse_answers, parse_review
from .metrics import aggregate
from .pay import MARKET_CURRENCY
from .routing import (
    MAX_EXPANSIONS,
    after_ask,
    after_choice,
    after_fetch,
    after_review,
    after_scope,
    unused_queries,
)
from .skills import STOP_CATEGORIES, Work, extract_group, partition
from .state import (
    Attempt,
    FetchResult,
    HiringRequest,
    JobsQuery,
    Market,
    PlanReview,
    Posting,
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


class Lane(TypedDict):
    batches_to_review: list[Work]


def verification_failure(state: ScoutState) -> Update:
    return {
        "status": "verification_failed",
        "brief": None,
        "metrics": None,
        "notes": [*state["notes"], "Brief withheld because evidence validation failed."],
    }


class SelectionError(Exception):
    """Safe message for a rejected model decision, with no provider payload."""


class Steps(Protocol):
    """Each adapter supplies data. It cannot select a destination node."""

    def interpret(self, raw: str, answers: tuple[ReplySet, ...]) -> HiringRequest: ...
    def answer(self, questions: tuple[Question, ...], index: int) -> ReplySet | None: ...
    def queries(self, request: HiringRequest, days: int) -> tuple[JobsQuery, ...]: ...
    def review(self, plan: SearchPlan) -> PlanReview | None: ...
    def extract_skills(self, payload: str, repair: bool) -> object: ...
    def prioritise(self, payload: str) -> object: ...
    def market(self) -> Market | None: ...
    def choose(
        self, options: tuple[JobsQuery, ...], previous: tuple[Attempt, ...]
    ) -> JobsQuery: ...
    def fetch(
        self, query: JobsQuery, index: int, target: int, existing: tuple[Posting, ...]
    ) -> FetchResult: ...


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
    base = policy or RunPolicy()
    run_policy = base.model_copy(
        update={"country": steps.market(), "analyse": base.analyse or base.brief}
    )

    def intake(state: ScoutInput) -> ScoutState:
        return initial_state(state, run_policy)

    def scope(state: ScoutState) -> Update:
        request = steps.interpret(state["raw_request"], tuple(state["answers"]))
        policy = state["policy"]
        if policy.country:
            request = request.model_copy(
                update={
                    "seniority": policy.seniority,
                    "work_mode": policy.work_mode,
                    "currency": policy.currency,
                }
            )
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
        if state["policy"].brief and reply.asked is None:
            reply = reply.model_copy(update={"asked": tuple(state["questions"])})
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
        options = unused_queries(state)
        if not options:
            raise ValueError("Cannot fetch without an unused query")
        # First use the requested title and window. Expand only after a thin result.
        allowed = options if state["attempts"] else options[:1]
        try:
            query = steps.choose(allowed, tuple(state["attempts"]))
            if query.model_copy(update={"order": None}) not in allowed:
                raise SelectionError("Rejected a query outside the agreed plan.")
        except SelectionError as exc:
            return {"query": None, "notes": [*state["notes"], str(exc)]}
        return {"query": query}

    def fetch(state: ScoutState) -> Update:
        query = state["query"]
        if query is None:
            raise ValueError("Fetch requires a query")
        plan = state["plan"]
        if plan is None:
            raise ValueError("Fetch requires a plan")
        try:
            result = steps.fetch(
                query, state["round_index"], plan.target, tuple(state["postings"].values())
            )
        except (TimeoutError, ConnectionError):
            # Adzuna already owns the page retry budget. Never retry the whole query here.
            result = FetchResult(error="The jobs service connection failed. Retry later.")
        postings = state["postings"].copy()
        for record in result.postings:
            postings.setdefault(record.source_id, record)
        country = state["policy"].country
        attempt = Attempt(
            query=query,
            query_fingerprint=query.fingerprint(country) if country else None,
            added_ids=tuple(k for k in postings if k not in state["postings"])
            if result.stats
            else (),
            stats=result.stats,
            received=result.stats.raw if result.stats else len(result.postings),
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
        if state["query"] is None:
            message = "Query selection failed. Kept previously collected records."
        elif state["attempts"][-1].error:
            message = "Kept the available records after a source failure."
        elif state["round_index"] >= MAX_EXPANSIONS:
            message = "Reached the search limit before meeting the target."
        else:
            message = "No unused query remains and the sample is below target."
        return {"status": "partial_evidence", "notes": [*state["notes"], message]}

    def ready(state: ScoutState) -> Update:
        if state["policy"].analyse:
            return {"status": "ready_for_analysis"}
        return Finish("ready_for_analysis", "Target met. Analysis is pending.")(state)

    def dispatch(state: ScoutState) -> list[Send] | str:
        if not state["policy"].analyse:
            return END
        chunks = partition(state["postings"].values())
        # At most two concurrent Send tasks, regardless of input size. Each task has
        # its own finite queue and retry budget. No shared error flags across runs.
        return [
            Send("extract_skills", Lane(batches_to_review=chunks[i::2]))
            for i in range(min(2, len(chunks)))
        ]

    slots = BoundedSemaphore(2)

    def extract_skills(state: Lane) -> Update:
        with slots:
            results = extract_group(state["batches_to_review"], steps.extract_skills)
        return {"batches": results}

    def merge_metrics(state: ScoutState) -> Update:
        times = [
            dt for a in state["attempts"] if a.stats and (dt := timestamp(a.stats.fetched_at))
        ]
        # The offline analysis fixture is denominated in USD.
        currency = state["request"].currency or MARKET_CURRENCY[state["policy"].country or "us"]
        partial = state["status"] == "partial_evidence"
        try:
            metrics = aggregate(
                state["postings"],
                state["batches"],
                currency=currency,
                as_of=max(times, default=None),
                partial=partial,
            )
        except ValueError:
            return verification_failure(state)
        notes = list(state["notes"])
        if metrics.skills.failed_ids:
            failures = sorted(
                {b.failure_category or b.error for b in state["batches"].values() if b.error}
            )
            notes.append(
                f"Skill extraction failed for {len(metrics.skills.failed_ids)} ads. "
                f"Reasons include {', '.join(failures)}. Demand and pay keep all ads."
            )
        skipped = sum(b.attempts == 0 for b in state["batches"].values())
        if skipped:
            notes.append(
                f"Skipped {skipped} queued skill batches after a provider refusal. "
                "Check access and quota before starting a new run."
            )
        incomplete = partial or bool(metrics.skills.failed_ids)
        rejected = sum(b.rejected for b in state["batches"].values())
        if rejected:
            notes.append(f"Discarded {rejected} skill mentions without matching text.")
        clipped = sum(len(b.truncated_ids) for b in state["batches"].values())
        if clipped:
            notes.append(f"Used shortened text for skill extraction on {clipped} ads.")
        if not metrics.pay.comparable_ids:
            notes.append("No comparable advertised salaries. Pay percentiles are unavailable.")
        elif len(metrics.pay.comparable_ids) < 5:
            notes.append("Fewer than five comparable ads. Treat pay as descriptive only.")
        if any(o.hours_assumed for o in metrics.pay.observations):
            notes.append("Used 2,080 hours/year for full-time hourly ads without stated hours.")
        if not times:
            notes.append("No valid retrieval time. Recency is unavailable.")
        return {
            "status": "partial_analysis" if incomplete else "analysed",
            "metrics": metrics,
            "notes": notes,
        }

    def after_metrics(state: ScoutState) -> str:
        if state["status"] == "verification_failed":
            return END
        return "write_brief" if state["policy"].brief else END

    def write_brief(state: ScoutState) -> Update:
        try:
            blocked = any(
                batch.failure_category in STOP_CATEGORIES for batch in state["batches"].values()
            )
            select = steps.prioritise if state["policy"].country and not blocked else None
            report = make_brief(state, select)
        except ValueError:
            return verification_failure(state)
        return {
            "status": "partial_brief" if report.run_notes.partial else "brief_ready",
            "brief": report,
        }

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
    builder.add_conditional_edges("choose_query", after_choice)
    builder.add_conditional_edges("fetch", after_fetch)
    builder.add_edge("broaden", "choose_query")

    exits = {
        "needs_input": Finish("needs_input", "Resolve the request or plan before searching."),
        "cancelled": Finish("cancelled", "The plan was cancelled before fetching."),
        "source_failed": Finish("source_failed", "The source failed without usable evidence."),
        "no_results": Finish("no_results", "No matches in the permitted searches."),
    }
    for name, node in exits.items():
        builder.add_node(name, node)
        builder.add_edge(name, END)
    builder.add_node("analyse_partial", partial)
    builder.add_node("analyse", ready)
    builder.add_node("extract_skills", extract_skills, input_schema=Lane)
    builder.add_node("merge_metrics", merge_metrics)
    for origin in ("analyse", "analyse_partial"):
        builder.add_conditional_edges(origin, dispatch, ["extract_skills", END])
    builder.add_edge("extract_skills", "merge_metrics")
    builder.add_node("write_brief", write_brief)
    builder.add_conditional_edges("merge_metrics", after_metrics, ["write_brief", END])
    builder.add_edge("write_brief", END)
    return builder.compile(checkpointer=checkpointer)
