"""Scripted test doubles. No network, model, credentials or real job postings."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .planning import interpret
from .state import (
    Attempt,
    FetchResult,
    HiringRequest,
    JobsQuery,
    PlanReview,
    Posting,
    Question,
    ReplySet,
    RetrievalStats,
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

    interpret = staticmethod(interpret)

    def extract_skills(self, payload: str, repair: bool) -> object:
        # Scripted vocabulary for the synthetic analysis demo only.
        terms = ("Python", "SQL", "Excel", "Postgres", "PostgreSQL", "Power BI", "PowerBI")
        return {
            "rows": [
                {
                    "row": row["row"],
                    "skills": [
                        term for term in terms if term in row["description"].split(", ")
                    ],
                }
                for row in json.loads(payload)
            ]
        }

    def prioritise(self, payload: str) -> object:
        raise AssertionError("Offline briefs use the deterministic summary")

    def market(self) -> None:
        return None

    def choose(
        self, options: tuple[JobsQuery, ...], previous: tuple[Attempt, ...]
    ) -> JobsQuery:
        return options[0]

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

    def fetch(
        self, query: JobsQuery, index: int, target: int, existing: tuple[Posting, ...]
    ) -> FetchResult:
        if index >= len(self.results):
            raise ValueError(f"No offline result configured for search {index + 1}")
        return self.results[index]


def analysis_fixture(role: str = "Data Analyst") -> FetchResult:
    """Ten synthetic ads with the five annual midpoints from the architecture review."""
    now = datetime(2026, 7, 1, 12, tzinfo=UTC)
    records = []
    for i, description in enumerate(
        (
            "SQL, Python, Postgres, PostgreSQL",
            "Python, Excel, PowerBI",
            "Power BI, SQL, Excel",
            "PostgreSQL, SQL, Python",
            "Excel, SQL, SQL",
            "Power BI, Python",
            "SQL, Postgres",
            "SQL, Excel",
            "Python, SQL",
            "Python, PowerBI",
        )
    ):
        pay = [70_000, 80_000, 90_000, 100_000, 110_000, 130_000, None, None, None, None][i]
        records.append(
            Posting(
                source_id=f"fixture:{i + 1:02d}",
                title=role,
                location="Austin, Texas",
                description=description,
                employer=["Sample Labs", "Sample Data", "Sample Metrics"][i % 3],
                posted_at=(now - timedelta(days=i + 1)).isoformat(),
                salary_min=pay - 5000 if pay else None,
                salary_max=pay + 5000 if pay else None,
                salary_currency="USD" if pay else None,
                salary_period="annual" if pay else None,
                salary_is_predicted=i == 5 if pay else None,
            )
        )
    return FetchResult(
        postings=tuple(records),
        stats=RetrievalStats(
            fetched_at=now.isoformat(),
            pages=1,
            requests=0,
            raw=len(records),
            invalid=0,
            excluded=0,
            duplicates=0,
            stop="target",
        ),
    )
