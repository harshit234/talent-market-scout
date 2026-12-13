"""Local, restartable conversations with one outstanding interrupt per thread."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from filelock import FileLock
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command, StateSnapshot
from pydantic import Field

from .graph import Steps, Workflow, build_graph
from .human import parse_answers, parse_review
from .report import REPORT_TYPES, MarketBrief
from .state import (
    Attempt,
    BatchResult,
    Compensation,
    Demand,
    Frequency,
    HiringRequest,
    JobsQuery,
    Market,
    MarketMetrics,
    PayObservation,
    PlanReview,
    Posting,
    Question,
    Record,
    ReplySet,
    RetrievalStats,
    RunPolicy,
    SearchPlan,
    SkillMatch,
    Skills,
    Status,
)


class SessionError(ValueError):
    """The requested thread or outstanding prompt cannot accept this action."""


class Turn(Record):
    """A view for the caller. Pending status comes from the actual graph interrupt."""

    thread_id: str
    interrupt_id: str | None
    status: Status | Literal["review_required"]
    raw_request: str
    request: HiringRequest
    questions: list[Question]
    answers: list[ReplySet]
    plan: SearchPlan | None
    review: PlanReview | None
    searches: list[Attempt]
    unique_records: int
    notes: list[str]
    country: Market | None = Field(default=None, exclude_if=lambda v: v is None)
    analysis_requested: bool = Field(default=False, exclude_if=lambda v: not v)
    brief_requested: bool = Field(default=False, exclude_if=lambda v: not v)
    brief: MarketBrief | None = Field(default=None, exclude_if=lambda v: v is None)
    metrics: MarketMetrics | None = Field(default=None, exclude_if=lambda v: v is None)
    batches: dict[str, BatchResult] = Field(default_factory=dict, exclude_if=lambda v: not v)
    listings: list[Posting] | None = Field(default=None, exclude_if=lambda v: v is None)


def view(thread_id: str, snapshot: StateSnapshot) -> Turn:
    if not snapshot.values:
        raise SessionError("Unknown thread. Check the thread ID and checkpoint database.")
    state = snapshot.values
    current_id = None
    status = state["status"]
    if snapshot.interrupts:
        (pending,) = snapshot.interrupts
        current_id = pending.id
        status = {"clarify": "clarification_required", "review": "review_required"}[
            pending.value["kind"]
        ]
    return Turn(
        thread_id=thread_id,
        interrupt_id=current_id,
        status=status,
        raw_request=state["raw_request"],
        request=state["request"],
        questions=state["questions"],
        answers=state["answers"],
        plan=state["plan"],
        review=state["review"],
        searches=state["attempts"],
        unique_records=len(state["postings"]),
        notes=state["notes"],
        country=state["policy"].country,
        analysis_requested=state["policy"].analyse,
        brief_requested=state["policy"].brief,
        brief=state["brief"],
        metrics=state["metrics"],
        batches=state["batches"],
        listings=list(state["postings"].values()) if state["policy"].country else None,
    )


class Sessions:
    """Serialize local read/check/resume operations. Release the lock before user input."""

    def __init__(self, database: Path, steps: Steps):
        self.database = database.expanduser().resolve()
        self.steps = steps

    @contextmanager
    def _open(self, policy: RunPolicy | None = None) -> Iterator[Workflow]:
        self.database.parent.mkdir(parents=True, exist_ok=True)
        serde = JsonPlusSerializer(
            allowed_msgpack_modules=[
                *REPORT_TYPES,
                HiringRequest,
                Question,
                ReplySet,
                RunPolicy,
                SearchPlan,
                PlanReview,
                JobsQuery,
                Attempt,
                Posting,
                RetrievalStats,
                MarketMetrics,
                BatchResult,
                Demand,
                Compensation,
                PayObservation,
                Skills,
                SkillMatch,
                Frequency,
            ]
        )
        # The file lock covers separate CLI processes using this same database.
        with (
            FileLock(str(self.database) + ".lock", timeout=10),
            closing(sqlite3.connect(self.database, check_same_thread=False)) as connection,
        ):
            saver = SqliteSaver(connection, serde=serde)
            yield build_graph(self.steps, policy, checkpointer=saver)

    def start(self, raw_request: str, *, policy: RunPolicy | None = None) -> Turn:
        thread_id = uuid4().hex
        config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
        with self._open(policy) as graph:
            graph.invoke({"raw_request": raw_request}, config, durability="sync")
            return view(thread_id, graph.get_state(config))

    def read(self, thread_id: str) -> Turn:
        with self._open() as graph:
            return view(thread_id, graph.get_state({"configurable": {"thread_id": thread_id}}))

    def resume(self, thread_id: str, interrupt_id: str, payload: dict[str, object]) -> Turn:
        config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
        with self._open() as graph:
            current = view(thread_id, graph.get_state(config))
            if current.country != self.steps.market():
                raise SessionError("Use the original retrieval mode and country to resume.")
            if current.interrupt_id is None:
                raise SessionError("This thread has no pending question or plan.")
            if current.interrupt_id != interrupt_id:
                raise SessionError("Stale or mismatched reply. Read the current prompt first.")

            # Reject malformed input before LangGraph persists any resume value.
            if current.status == "clarification_required":
                parse_answers(current.questions, payload)
            else:
                parse_review(payload)
            graph.invoke(Command(resume={interrupt_id: payload}), config, durability="sync")
            return view(thread_id, graph.get_state(config))
