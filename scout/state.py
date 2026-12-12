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
    # Preserve the exact prompts for the final run notes, even after scope changes.
    # SQLite checkpoints decode tuples as lists. Allow only the container conversion.
    asked: Annotated[tuple[Question, ...], Field(strict=False)] | None = None
    role: Text | None = None
    location: Text | None = None


class JobsQuery(Record):
    title: Text
    location: Text
    days: PositiveInt


class SearchPlan(Record):
    queries: tuple[JobsQuery, ...] = Field(min_length=1, strict=False)
    target: PositiveInt


class PlanReview(Record):
    action: Literal["approve", "edit", "cancel"]
    target: int | None = None
    days: int | None = None

    def valid(self) -> bool:
        if self.action != "edit":
            return self.target is None and self.days is None
        return (
            (self.target is not None or self.days is not None)
            and (self.target is None or self.target > 0)
            and (self.days is None or 1 <= self.days <= 60)
        )

    def apply(self, plan: SearchPlan) -> SearchPlan:
        if not self.valid() or self.action != "edit":
            raise ValueError("Expected a valid plan edit")
        queries = plan.queries
        if self.days is not None:
            # Apply the explicit window to all title variants, including later rounds.
            queries = tuple(
                dict.fromkeys(
                    JobsQuery(title=q.title, location=q.location, days=self.days)
                    for q in queries
                )
            )
        return SearchPlan(queries=queries, target=self.target or plan.target)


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
