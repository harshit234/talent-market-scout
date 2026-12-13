"""Run state and validated records exchanged between graph nodes."""

import hashlib
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints, TypeAdapter

from .report import MarketBrief

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Market = Literal["in", "us", "gb"]
Order = Literal["date", "relevance"]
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
    "analysed",
    "partial_analysis",
    "brief_ready",
    "partial_brief",
    "verification_failed",
]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Preferences(Record):
    seniority: Literal["Junior", "Senior", "Lead", "Principal"] | None = None
    work_mode: Literal["Remote", "Hybrid", "On-site"] | None = None
    currency: Literal["GBP", "INR", "USD"] | None = None


class RunPolicy(Preferences):
    analyse: bool = False
    brief: bool = False
    country: Market | None = None
    target: PositiveInt = 50
    review_required: bool = False
    window_days: PositiveInt = 30


class HiringRequest(Preferences):
    role: Text | None = None
    location: Text | None = None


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
    order: Order | None = Field(default=None, exclude_if=lambda v: v is None)
    title: Text
    location: Text
    days: PositiveInt

    def identity(self) -> tuple[str, str, int]:
        """Changing sort order, spacing or case does not buy an extra search."""
        return (
            " ".join(self.title.casefold().split()),
            " ".join(self.location.casefold().split()),
            self.days,
        )

    def fingerprint(self, country: Market) -> str:
        parts = (country, *self.identity())
        return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()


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
    """Raw evidence. Pay units and disclosure are not inferred from a missing field."""

    source_id: Text
    title: str | None = None
    location: str | None = None
    employer: str | None = None
    url: str | None = None
    posted_at: str | None = None
    description: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_is_predicted: bool | None = None
    salary_currency: Text | None = Field(default=None, exclude_if=lambda v: v is None)
    salary_period: Text | None = Field(default=None, exclude_if=lambda v: v is None)
    contract_time: Text | None = Field(default=None, exclude_if=lambda v: v is None)
    weekly_hours: float | None = Field(default=None, exclude_if=lambda v: v is None)


StopReason = Literal["exhausted", "target", "page_limit", "error"]


class RetrievalStats(Record):
    fetched_at: str
    pages: int
    requests: int
    raw: int
    invalid: int
    excluded: int
    duplicates: int
    stop: StopReason


class FetchResult(Record):
    stats: RetrievalStats | None = Field(default=None, exclude_if=lambda v: v is None)
    postings: tuple[Posting, ...] = ()
    error: Text | None = None


class Attempt(Record):
    query_fingerprint: str | None = Field(default=None, exclude_if=lambda v: v is None)
    added_ids: tuple[Text, ...] = Field(default=(), strict=False, exclude_if=lambda v: not v)
    stats: RetrievalStats | None = Field(default=None, exclude_if=lambda v: v is None)
    query: JobsQuery
    received: int = Field(ge=0)
    added: int = Field(ge=0)
    error: Text | None


class SkillMatch(Record):
    source_id: Text
    skill: Text
    field: Literal["title", "description"]
    start: int
    quote: Text


class BatchResult(Record):
    posting_ids: list[Text]
    matches: list[SkillMatch]
    attempts: int
    truncated_ids: list[Text]
    rejected: int = 0
    failure_category: str | None = Field(default=None, exclude_if=lambda v: v is None)
    error: Literal["provider_error", "invalid_output"] | None = None


def merge_batches(
    left: dict[str, BatchResult], right: dict[str, BatchResult]
) -> dict[str, BatchResult]:
    """The same checkpoint can replay. Never double-count or silently overwrite it."""
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            raise ValueError(f"Conflicting result for batch {key}")
    return dict(sorted((left | right).items()))


class Frequency(Record):
    name: Text
    count: PositiveInt
    posting_ids: list[Text]


class Demand(Record):
    count: PositiveInt
    posting_ids: list[Text]
    as_of: str | None
    dated_ids: list[Text]
    recent_ids: list[Text]
    recent_pct: float | None
    employers: list[Frequency]
    unidentified_employer_ids: list[Text]


class PayObservation(Record):
    source_id: Text
    disclosed: bool
    exclusion: str | None = None
    quote: str | None = None
    currency: str | None = None
    period: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    multiplier: float | None = None
    hours_assumed: bool = False
    annual_midpoint: float | None = None


class Compensation(Record):
    currency: Text
    period: Literal["annual"] = "annual"
    disclosed_ids: list[Text]
    disclosure_pct: float
    comparable_ids: list[Text]
    comparable_pct: float
    p25: float | None
    median: float | None
    p75: float | None
    observations: list[PayObservation]


class Skills(Record):
    reviewed_ids: list[Text]
    failed_ids: list[Text]
    coverage_pct: float
    ranking: list[Frequency]


class MarketMetrics(Record):
    retrieval_partial: bool
    demand: Demand
    pay: Compensation
    skills: Skills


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
    batches: Annotated[dict[str, BatchResult], merge_batches]
    metrics: MarketMetrics | None
    brief: MarketBrief | None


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
