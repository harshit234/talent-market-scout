"""Scripted test doubles. No network, model, credentials or real job postings."""

from dataclasses import dataclass

from .state import (
    FetchResult,
    HiringRequest,
    JobsQuery,
    PlanReview,
    Posting,
    Question,
    ReplySet,
    SearchPlan,
)


def sample(*ids: int, error: str | None = None) -> FetchResult:
    return FetchResult(
        postings=tuple(Posting(source_id=f"fixture:{i}") for i in ids), error=error
    )


@dataclass(frozen=True)
class OfflineSteps:
    """Fixtures are immutable. Every invocation reads its own indexes from graph state."""

    results: tuple[FetchResult, ...] = ()
    replies: tuple[ReplySet, ...] = ()
    decision: PlanReview | None = None
    variants: tuple[str, ...] = ()
    extend_window: bool = False

    def interpret(self, raw: str, answers: tuple[ReplySet, ...]) -> HiringRequest:
        # Small rule-based parser for "role, location" and the demo ambiguity cases.
        role, _, location = raw.partition(",")
        for answer in answers:
            role = answer.role or role
            location = answer.location or location
        role, location = role.strip(), location.strip()
        vague = {
            "",
            "?",
            "any",
            "anything",
            "anywhere",
            "unsure",
            "not sure",
            "unknown",
            "i don't know",
            "idk",
            "no idea",
            "whatever",
        }
        return HiringRequest(
            role=None if role.casefold() in vague | {"engineer"} else role,
            location=None if location.casefold() in vague | {"texas"} else location,
        )

    def answer(self, questions: tuple[Question, ...], index: int) -> ReplySet | None:
        return self.replies[index] if index < len(self.replies) else None

    def queries(self, request: HiringRequest, days: int) -> tuple[JobsQuery, ...]:
        if not request.role or not request.location:
            raise ValueError("Cannot build a search for an unresolved request")
        queries = [
            JobsQuery(title=title, location=request.location, days=days)
            for title in (request.role, *self.variants)
        ]
        if self.extend_window and days < 60:
            queries.append(JobsQuery(title=request.role, location=request.location, days=60))
        return tuple(queries)

    def review(self, plan: SearchPlan) -> PlanReview | None:
        return self.decision

    def fetch(self, query: JobsQuery, index: int) -> FetchResult:
        if index >= len(self.results):
            raise ValueError(f"No offline result configured for search {index + 1}")
        return self.results[index]
