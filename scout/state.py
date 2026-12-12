"""Run state and validated records exchanged between graph nodes."""

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints, TypeAdapter

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Round = Literal[0, 1, 2]
Status = Literal[
    "running",
    "clarification_required",
    "needs_input",
    "cancelled",
    "source_failed",
    "no_results",
    "ready_for_analysis",
    "partial_evidence",
]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RunPolicy(Record):
    target: PositiveInt = 50
    review_required: bool = False
    window_days: PositiveInt = 30


class HiringRequest(Record):
    role: Text | None = None
    location: Text | None = None
    seniority: Text | None = None
    work_mode: Text | None = None
    currency: Text | None = None


class Question(Record):
    field: Literal["role", "location"]
    prompt: Text


class ReplySet(Record):
    # A vague or empty reply also consumes a clarification attempt.
    role: Text | None = None
    location: Text | None = None


class JobsQuery(Record):
    title: Text
    location: Text
    days: PositiveInt


class SearchPlan(Record):
    queries: tuple[JobsQuery, ...] = Field(min_length=1)
    target: PositiveInt


class PlanReview(Record):
    # The offline reviewer can propose a target change only.
    action: Literal["approve", "edit", "cancel"]
    target: int | None = None


class Posting(Record):
    """Only stable, source-qualified IDs are needed for the routing prototype."""

    source_id: Text


class FetchResult(Record):
    postings: tuple[Posting, ...] = ()
    error: Text | None = None


class Attempt(Record):
    query: JobsQuery
    received: int = Field(ge=0)
    added: int = Field(ge=0)
    error: Text | None


class BatchResult(Record):
    posting_ids: tuple[Text, ...]


class ScoutInput(TypedDict):
    raw_request: str


_INPUT = TypeAdapter(ScoutInput)


class ScoutState(ScoutInput):
    request: HiringRequest
    questions: list[Question]
    answers: list[ReplySet]
    policy: RunPolicy
    plan: SearchPlan | None
    review: PlanReview | None
    round_index: Round
    query: JobsQuery | None
    attempts: list[Attempt]
    postings: dict[str, Posting]
    notes: list[str]
    status: Status
    # Only the analytics and brief sprints will populate these fields.
    batches: dict[str, BatchResult]
    metrics: None
    brief: None


def initial_state(data: ScoutInput, policy: RunPolicy) -> ScoutState:
    """A new request never inherits evidence, replies or counters from another run."""
    # TypedDict constrains callers statically. Validate untyped input at runtime too.
    data = _INPUT.validate_python(data, strict=True)
    return ScoutState(
        raw_request=data["raw_request"],
        request=HiringRequest(),
        questions=[],
        answers=[],
        policy=policy,
        plan=None,
        review=None,
        round_index=0,
        query=None,
        attempts=[],
        postings={},
        notes=[],
        status="running",
        batches={},
        metrics=None,
        brief=None,
    )
