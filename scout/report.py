"""The serialisable brief contract. Rendering and model selection use the same evidence."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .evidence import (
    Confidence,
    Label,
    confidence,
    employer_key,
    outlook_rule,
    quartiles,
    recency,
    timestamp,
)

Population = Literal["sample", "dated", "identified", "reviewed"]
Origin = Literal["gemini", "template", "fallback"]


class ReportRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Insight(ReportRecord):
    metric_id: str
    finding: str
    confidence: Confidence
    support: int = Field(ge=0)
    posting_ids: list[str]
    denominator: int = Field(ge=0)
    population: Population

    @model_validator(mode="after")
    def counts(self) -> Self:
        if (
            len(self.posting_ids) != self.support
            or len(set(self.posting_ids)) != self.support
            or self.support > self.denominator
        ):
            raise ValueError("Insight support does not match its evidence")
        return self


class SalaryBand(ReportRecord):
    currency: str
    period: Literal["annual"] = "annual"
    lower: float
    median: float
    upper: float
    metric_id: Literal["pay.range"] = "pay.range"


class Recommendations(ReportRecord):
    job_title: str
    salary_band: SalaryBand | None
    salary_guidance: str
    top_skills: list[str]
    skill_metric_ids: list[str]


class HiringOutlook(ReportRecord):
    label: Label
    reason: str
    confidence: Confidence
    assumption: bool
    eligible_ids: list[str]
    active_ids: list[str]
    active_employers: int


class Clarification(ReportRecord):
    question: str
    answer: str | None


class SearchNote(ReportRecord):
    title: str
    location: str
    days: int
    added: int
    failed: bool


class RunNotes(ReportRecord):
    requested: str
    questions: list[Clarification]
    review: Literal["approve", "edit", "automatic"]
    target: int
    searches: list[SearchNote]
    postings_analysed: int
    skill_rows_reviewed: int
    retrieval_partial: bool
    partial: bool
    assumptions: list[str]
    warnings: list[str]
    summary_source: Origin


class Source(ReportRecord):
    source_id: str
    title: str | None
    employer: str | None
    posted_at: str | None
    url: str | None
    pay_disclosed: bool
    pay_quote: str | None
    annual_midpoint: float | None = Field(gt=0, allow_inf_nan=False)
    skills_reviewed: bool
    pay_exclusion: str | None
    skill_quotes: dict[str, str]


class MarketBrief(ReportRecord):
    mode: Literal["live_adzuna", "offline_fixture"]
    role: str
    location: str
    as_of: str | None
    summary: str
    summary_metric_ids: list[str] = Field(min_length=2, max_length=3)
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
    sources: list[Source]

    @model_validator(mode="after")
    def references(self) -> Self:
        ids = {s.source_id for s in self.sources}
        if (
            not ids
            or len(ids) != len(self.sources)
            or len(ids) != self.run_notes.postings_analysed
        ):
            raise ValueError("The brief requires a nonempty, unique sample")
        facts = {f.metric_id: f for f in self.insights}
        if len(facts) != len(self.insights) or any(
            not set(f.posting_ids) <= ids or f.denominator > len(ids) for f in self.insights
        ):
            raise ValueError("Invalid metric or source reference")
        expected = {
            "volume": ids,
            "pay.range": {s.source_id for s in self.sources if s.annual_midpoint is not None},
            "pay.disclosure": {s.source_id for s in self.sources if s.pay_disclosed},
        }
        for key, posting_ids in expected.items():
            if key not in facts or set(facts[key].posting_ids) != posting_ids:
                raise ValueError("Finding does not match its sources")
        if sum(s.skills_reviewed for s in self.sources) != self.run_notes.skill_rows_reviewed:
            raise ValueError("Incorrect skill coverage")
        selected = self.summary_metric_ids
        if (
            selected[0] != "volume"
            or len(set(selected)) != len(selected)
            or any(key not in facts for key in selected)
            or self.summary != " ".join(facts[key].finding for key in selected)
        ):
            raise ValueError("Summary must consist of approved facts")
        rec = self.recommendations
        if len(rec.top_skills) != len(rec.skill_metric_ids) or any(
            key not in facts for key in rec.skill_metric_ids
        ):
            raise ValueError("Missing skill evidence")
        if rec.job_title != self.role:
            raise ValueError("Suggested title must match the confirmed role")
        for skill, key in zip(rec.top_skills, rec.skill_metric_ids, strict=True):
            support = {s.source_id for s in self.sources if skill in s.skill_quotes}
            if not support or support != set(facts[key].posting_ids):
                raise ValueError("Unverified skill recommendation")
        band = rec.salary_band
        if band and (
            "pay.range" not in facts
            or facts["pay.range"].support < 5
            or not 0 < band.lower <= band.median <= band.upper
        ):
            raise ValueError("Unsupported pay recommendation")
        if (band is not None) != (facts["pay.range"].support >= 5):
            raise ValueError("Salary guidance disagrees with comparable sample size")
        outlook = self.hiring_outlook
        if band and (band.lower, band.median, band.upper) != quartiles(
            [s.annual_midpoint for s in self.sources if s.annual_midpoint is not None]
        ):
            raise ValueError("Salary band differs from source quartiles")
        as_of = timestamp(self.as_of)
        dated, recent = set(), set()
        employers = {}
        for source in self.sources:
            pid = source.source_id
            is_recent = recency(source.posted_at, as_of)
            if is_recent is not None:
                dated.add(pid)
                if is_recent:
                    recent.add(pid)
            if name := employer_key(source.employer):
                employers[pid] = name
        if "recency" not in facts or set(facts["recency"].posting_ids) != recent:
            raise ValueError("Recency differs from the dated ads")
        eligible = dated.intersection(employers)
        active = eligible.intersection(recent)
        count = len({employers[pid] for pid in active})
        n, total = len(eligible), len(ids)
        label, assumption = outlook_rule(n, total, count)
        partial = self.run_notes.retrieval_partial
        if (
            outlook.eligible_ids != sorted(eligible)
            or outlook.active_ids != sorted(active)
            or outlook.active_employers != count
            or outlook.label != label
            or outlook.assumption != assumption
            or outlook.confidence != ("Low" if assumption else confidence(n, n, total, partial))
        ):
            raise ValueError("Invalid hiring outlook evidence")
        denominators = {
            "sample": total,
            "dated": len(dated),
            "identified": len(employers),
            "reviewed": self.run_notes.skill_rows_reviewed,
        }
        for fact in self.insights:
            base = denominators[fact.population]
            usable = fact.support if fact.metric_id.startswith("pay.") else base
            if fact.denominator != base or fact.confidence != confidence(
                fact.support, usable, total, partial
            ):
                raise ValueError("Evidence coverage or confidence is inconsistent")
        return self


REPORT_TYPES = (
    MarketBrief,
    Insight,
    Recommendations,
    SalaryBand,
    HiringOutlook,
    Clarification,
    SearchNote,
    RunNotes,
    Source,
)
