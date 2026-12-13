"""The serialisable brief contract. Rendering and model selection use the same evidence."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import claims
from .evidence import (
    Confidence,
    Label,
    canonical_skill,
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
    comparison_currency: str | None = Field(
        default=None, pattern="^(USD|GBP|INR)$", exclude_if=lambda v: v is None
    )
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
        """Derive each allowed claim from the exported rows, independently of cached metrics."""
        ids = {s.source_id for s in self.sources}
        total = len(ids)
        notes = self.run_notes
        if not ids or total != len(self.sources) or total != notes.postings_analysed:
            raise ValueError("The brief requires a nonempty, unique sample")
        if (
            not 1 <= len(notes.searches) <= 3
            or sum(q.added for q in notes.searches) != total
            or any(q.added < 0 or q.days <= 0 for q in notes.searches)
            or notes.target < 1
            or notes.retrieval_partial
            != (total < notes.target or any(q.failed for q in notes.searches))
        ):
            raise ValueError("Search coverage disagrees with the retained sample")
        as_of = timestamp(self.as_of)
        dated: set[str] = set()
        recent: set[str] = set()
        named: dict[str, str] = {}
        company_names: dict[str, str] = {}
        companies: dict[str, set[str]] = {}
        skills: dict[str, set[str]] = {}
        reviewed = 0
        for source in self.sources:
            pid = source.source_id
            is_recent = recency(source.posted_at, as_of)
            if is_recent is not None:
                dated.add(pid)
                if is_recent:
                    recent.add(pid)
            if source.employer and (key := employer_key(source.employer)):
                named[pid] = key
                companies.setdefault(key, set()).add(pid)
                company_names.setdefault(key, " ".join(source.employer.split()))
            reviewed += int(source.skills_reviewed)
            for name, quote in source.skill_quotes.items():
                if (
                    not source.skills_reviewed
                    or len(quote) > 80
                    or not quote.isprintable()
                    or not quote
                    or " ".join(canonical_skill(quote).split()).casefold() != name.casefold()
                ):
                    raise ValueError("Skill label disagrees with its quoted text")
                skills.setdefault(name, set()).add(pid)

        if reviewed != notes.skill_rows_reviewed or notes.partial != (
            notes.retrieval_partial or reviewed < total
        ):
            raise ValueError("Incorrect skill coverage")
        facts = {f.metric_id: f for f in self.insights}
        if len(facts) != len(self.insights):
            raise ValueError("Repeated metric identifier")
        remaining = set(facts)

        def check(
            key: str, text: str, support: set[str], base: int, population: Population = "sample"
        ) -> None:
            fact = facts.get(key)
            usable = len(support) if key.startswith("pay.") else base
            if (
                fact is None
                or fact.finding != text
                or fact.population != population
                or fact.denominator != base
                or set(fact.posting_ids) != support
                or fact.confidence
                != confidence(len(support), usable, total, notes.retrieval_partial)
            ):
                raise ValueError("Finding disagrees with the retained sources")
            remaining.remove(key)

        check(
            "volume",
            claims.volume(total, notes.retrieval_partial, self.role, self.location),
            ids,
            total,
        )
        check("recency", claims.recent(len(recent), len(dated)), recent, len(dated), "dated")
        leaders = sorted(companies, key=lambda k: (-len(companies[k]), k))[:3]
        for i, company in enumerate(leaders, 1):
            group = companies[company]
            check(
                f"employer.{i}",
                claims.employer(company_names[company], len(group), len(named)),
                group,
                len(named),
                "identified",
            )
        if not named:
            check("employers", claims.NO_EMPLOYERS, set(), 0, "identified")

        disclosed = {s.source_id for s in self.sources if s.pay_disclosed}
        comparable = {s.source_id for s in self.sources if s.annual_midpoint is not None}
        check("pay.disclosure", claims.disclosure(len(disclosed), total), disclosed, total)
        if not comparable <= disclosed or any(
            (s.pay_exclusion is None) != (s.annual_midpoint is not None) for s in self.sources
        ):
            raise ValueError("Comparable pay must be disclosed and eligible")
        values = quartiles(
            [s.annual_midpoint for s in self.sources if s.annual_midpoint is not None]
        )
        currency = self._currency(values, len(comparable), facts.get("pay.range"))
        check("pay.range", claims.salary(currency, len(comparable), values), comparable, total)
        rec = self.recommendations
        band_values = values if len(comparable) >= 5 else None
        band = None
        if band_values:
            lower, median, upper = band_values
            band = SalaryBand(currency=currency, lower=lower, median=median, upper=upper)
        if rec.salary_band != band or rec.salary_guidance != claims.guidance(
            currency, band_values
        ):
            raise ValueError("Salary recommendation disagrees with source quartiles")

        ranked = sorted(skills, key=lambda k: (-len(skills[k]), k.casefold()))
        if (
            rec.job_title != self.role
            or len(ranked) > 3
            or rec.top_skills != ranked
            or rec.skill_metric_ids != [f"skill.{i + 1}" for i in range(len(ranked))]
        ):
            raise ValueError("Unsupported title or skill ranking")
        for i, name in enumerate(ranked, 1):
            group = skills[name]
            check(
                f"skill.{i}",
                claims.skill(name, len(group), reviewed),
                group,
                reviewed,
                "reviewed",
            )
        if not ranked:
            check("skills", claims.missing_skills(reviewed), set(), reviewed, "reviewed")
        selected = self.summary_metric_ids
        if (
            remaining
            or selected[0] != "volume"
            or len(set(selected)) != len(selected)
            or any(k not in facts for k in selected)
            or self.summary != " ".join(facts[k].finding for k in selected)
        ):
            raise ValueError("Summary and findings must contain only approved facts")
        eligible = dated.intersection(named)
        active = eligible.intersection(recent)
        count = len({named[pid] for pid in active})
        n = len(eligible)
        label, assumption = outlook_rule(n, total, count)
        outlook = self.hiring_outlook
        if (
            outlook.eligible_ids != sorted(eligible)
            or outlook.active_ids != sorted(active)
            or outlook.active_employers != count
            or outlook.label != label
            or outlook.assumption != assumption
            or outlook.reason != claims.reason(n, total, count, assumption)
            or outlook.confidence
            != ("Low" if assumption else confidence(n, n, total, notes.retrieval_partial))
        ):
            raise ValueError("Invalid hiring outlook evidence")
        return self

    def _currency(
        self, values: tuple[float, float, float] | None, count: int, finding: Insight | None
    ) -> str:
        if self.mode == "offline_fixture":
            if self.comparison_currency not in (None, "USD"):
                raise ValueError("Synthetic fixtures are denominated in USD")
            return "USD"
        if self.comparison_currency:
            return self.comparison_currency
        # Sprint 5 and 6 exports lacked an explicit currency when no band was available.
        # Recognise only a complete, matching sentence in one of the supported currencies.
        for code in ("USD", "GBP", "INR"):
            if finding and finding.finding == claims.salary(code, count, values):
                return code
        raise ValueError("Missing comparison currency")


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
