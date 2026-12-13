"""Compile numeric claims from source records. A model can only prioritise verified facts."""

import json
from collections.abc import Callable

from pydantic import Field, ValidationError

from .evidence import confidence, outlook_rule, timestamp
from .listings import safe_link
from .metrics import aggregate
from .pay import MARKET_CURRENCY
from .provider import classify
from .report import (
    Clarification,
    HiringOutlook,
    Insight,
    MarketBrief,
    Origin,
    Population,
    Recommendations,
    RunNotes,
    SalaryBand,
    SearchNote,
    Source,
)
from .state import Demand, MarketMetrics, Record, ScoutState

type Selector = Callable[[str], object]


class Highlights(Record):
    highlights: list[str] = Field(min_length=1, max_length=2)


def outlook(d: Demand, partial: bool) -> HiringOutlook:
    """Count employer groups with recent ads only after measuring date and employer coverage."""
    identified = {pid for employer in d.employers for pid in employer.posting_ids}
    eligible = identified.intersection(d.dated_ids)
    active = eligible.intersection(d.recent_ids)
    employers = sum(bool(active.intersection(e.posting_ids)) for e in d.employers)
    n = len(eligible)
    label, assumption = outlook_rule(n, d.count, employers)
    if assumption:
        threshold = "30 qualifying ads" if n < 30 else "80% coverage"
        reason = (
            f"Planning assumption. {n} of {d.count} ads have a date and named "
            f"employer, below the minimum of {threshold}."
        )
    else:
        reason = (
            f"Among {n} dated ads with named employers, {employers} distinct "
            f"{'employer' if employers == 1 else 'employers'} posted in the last seven days."
        )
    return HiringOutlook(
        label=label,
        reason=reason,
        assumption=assumption,
        confidence="Low" if assumption else confidence(n, n, d.count, partial),
        eligible_ids=sorted(eligible),
        active_ids=sorted(active),
        active_employers=employers,
    )


def amount(value: float) -> str:
    return f"{value:,.2f}".removesuffix(".00")


def findings(metrics: MarketMetrics, role: str, location: str) -> list[Insight]:
    d, p, s = metrics.demand, metrics.pay, metrics.skills
    total = d.count
    identified = total - len(d.unidentified_employer_ids)
    reviewed = len(s.reviewed_ids)
    result: list[Insight] = []

    def add(
        key: str,
        sentence: str,
        ids: list[str],
        population: Population = "sample",
        usable: int | None = None,
    ) -> None:
        base = {
            "sample": total,
            "dated": len(d.dated_ids),
            "identified": identified,
            "reviewed": reviewed,
        }[population]
        result.append(
            Insight(
                metric_id=key,
                finding=sentence,
                posting_ids=ids,
                support=len(ids),
                population=population,
                denominator=base,
                confidence=confidence(
                    len(ids),
                    base if usable is None else usable,
                    total,
                    metrics.retrieval_partial,
                ),
            )
        )

    sample = "partial sample" if metrics.retrieval_partial else "sample"
    add(
        "volume",
        f"The {sample} covers {total} unique "
        f"{'posting' if total == 1 else 'postings'} for {role} in {location}.",
        d.posting_ids,
    )
    if d.recent_pct is not None:
        add(
            "recency",
            f"Of {len(d.dated_ids)} dated ads, {len(d.recent_ids)} appeared "
            f"in the last seven days ({d.recent_pct:g}%).",
            d.recent_ids,
            "dated",
        )
    else:
        add(
            "recency",
            "Posting dates were insufficient to measure recent activity.",
            [],
            "dated",
        )
    for i, e in enumerate(d.employers[:3], 1):
        add(
            f"employer.{i}",
            f"{e.name} accounted for {e.count} of {identified} ads with a named employer.",
            e.posting_ids,
            "identified",
        )
    if not identified:
        add("employers", "No usable employer names were available.", [], "identified")
    add(
        "pay.disclosure",
        f"Pay was disclosed in {len(p.disclosed_ids)} of {total} ads ({p.disclosure_pct:g}%).",
        p.disclosed_ids,
        usable=len(p.disclosed_ids),
    )
    count = len(p.comparable_ids)
    if p.median is not None and p.p25 is not None and p.p75 is not None:
        if count == 1:
            pay_text = f"The only comparable annual figure was {p.currency} {amount(p.median)}."
        else:
            pay_text = (
                f"Across {count} comparable ads, median annual pay was {p.currency} "
                f"{amount(p.median)}, with the middle 50% between "
                f"{amount(p.p25)} and {amount(p.p75)}."
            )
    else:
        pay_text = f"No ad supported a comparable annual figure in {p.currency}."
    add("pay.range", pay_text, p.comparable_ids, usable=count)
    for i, skill in enumerate(s.ranking[:3], 1):
        add(
            f"skill.{i}",
            f"{skill.name} appeared in {skill.count} of {reviewed} ads reviewed for skills.",
            skill.posting_ids,
            "reviewed",
        )
    if not s.ranking:
        text = (
            "No skill mentions could be verified in the reviewed excerpts."
            if reviewed
            else "Skill extraction was unavailable for this sample."
        )
        add("skills", text, [], "reviewed")
    return result


def recommend(metrics: MarketMetrics, role: str) -> Recommendations:
    pay = metrics.pay
    band = None
    if (
        len(pay.comparable_ids) >= 5
        and pay.p25 is not None
        and pay.p75 is not None
        and pay.median is not None
    ):
        band = SalaryBand(
            currency=pay.currency, lower=pay.p25, upper=pay.p75, median=pay.median
        )
        guidance = (
            f"Use {pay.currency} {amount(band.lower)} to {amount(band.upper)} annually "
            "as a starting range. Check it against the role’s seniority and budget."
        )
    else:
        guidance = (
            "Confirm the budget before publishing a salary range. "
            "Fewer than five ads had comparable pay."
        )
    skills = [item.name for item in metrics.skills.ranking[:3]]
    return Recommendations(
        job_title=role,
        salary_band=band,
        salary_guidance=guidance,
        top_skills=skills,
        skill_metric_ids=[f"skill.{i + 1}" for i in range(len(skills))],
    )


def evidence(state: ScoutState, metrics: MarketMetrics) -> list[Source]:
    pay = {o.source_id: o for o in metrics.pay.observations}
    quotes: dict[str, dict[str, str]] = {pid: {} for pid in metrics.demand.posting_ids}
    selected = {item.name.casefold(): item.name for item in metrics.skills.ranking[:3]}
    for batch in state["batches"].values():
        if batch.error:
            continue
        for match in batch.matches:
            if name := selected.get(match.skill.casefold()):
                quotes[match.source_id][name] = match.quote
    reviewed = set(metrics.skills.reviewed_ids)
    sources = []
    for pid in metrics.demand.posting_ids:
        ad = state["postings"][pid]
        sources.append(
            Source(
                source_id=pid,
                title=ad.title,
                employer=ad.employer,
                posted_at=ad.posted_at,
                url=safe_link(ad.url),
                annual_midpoint=pay[pid].annual_midpoint,
                pay_disclosed=pay[pid].disclosed,
                pay_quote=pay[pid].quote,
                skills_reviewed=pid in reviewed,
                pay_exclusion=pay[pid].exclusion,
                skill_quotes=quotes[pid],
            )
        )
    return sources


def checked_metrics(state: ScoutState) -> MarketMetrics:
    """Rebuild from retained rows, independently of a cached result or proposed summary."""
    plan = state["plan"]
    if not plan or not state["postings"] or not state["attempts"]:
        raise ValueError("No evidence to summarise")
    times = [dt for a in state["attempts"] if a.stats and (dt := timestamp(a.stats.fetched_at))]
    partial = len(state["postings"]) < plan.target or bool(state["attempts"][-1].error)
    expected = aggregate(
        state["postings"],
        state["batches"],
        currency=MARKET_CURRENCY[state["policy"].country or "us"],
        as_of=max(times, default=None),
        partial=partial,
    )
    if state["metrics"] != expected:
        raise ValueError("Metrics disagree with the retained evidence")
    return expected


def choose(
    facts: list[Insight], select: Selector | None
) -> tuple[list[str], Origin, str | None]:
    choices = {
        f.metric_id: {"finding": f.finding, "confidence": f.confidence}
        for f in facts
        if f.metric_id != "volume"
    }
    second = "skill.1" if "skill.1" in choices else "recency"
    default = ["volume", second, "pay.range"]
    if select is None:
        return default, "template", None
    try:
        keys = Highlights.model_validate(select(json.dumps(choices))).highlights
        if len(set(keys)) == len(keys) and all(key in choices for key in keys):
            return ["volume", *keys], "gemini", None
        reason = "invalid_keys"
    except ValidationError:
        reason = "invalid_output"
    except Exception as exc:
        # Never persist raw SDK exceptions, URLs or model responses.
        reason = classify(exc)
    return default, "fallback", f"Summary selection failed ({reason})."


def make_brief(state: ScoutState, select: Selector | None = None) -> MarketBrief:
    metrics = checked_metrics(state)
    role, location = state["request"].role, state["request"].location
    plan = state["plan"]
    if not role or not location or not plan:
        raise ValueError("Missing scope")
    facts = findings(metrics, role, location)
    keys, origin, warning = choose(facts, select)
    sentences = {f.metric_id: f.finding for f in facts}
    assumptions = [
        "Counts describe the retrieved sample. Employer activity is a proxy for competition. "
        "It cannot establish candidate supply or time to hire.",
        "The suggested title follows the confirmed request. Skills count once per reviewed ad.",
        "Pay uses fixed amounts or range midpoints in one currency. Estimates are excluded.",
    ]
    notes = RunNotes(
        requested=state["raw_request"],
        questions=[
            Clarification(question=q.prompt, answer=getattr(reply, q.field))
            for reply in state["answers"]
            for q in reply.asked or ()
        ],
        review="edit"
        if state["review"] and state["review"].action == "edit"
        else "approve"
        if state["review"]
        else "automatic",
        target=plan.target,
        searches=[
            SearchNote(
                title=a.query.title,
                location=a.query.location,
                days=a.query.days,
                added=a.added,
                failed=bool(a.error),
            )
            for a in state["attempts"]
        ],
        postings_analysed=metrics.demand.count,
        skill_rows_reviewed=len(metrics.skills.reviewed_ids),
        retrieval_partial=metrics.retrieval_partial,
        partial=metrics.retrieval_partial or bool(metrics.skills.failed_ids),
        assumptions=assumptions,
        warnings=[*state["notes"], warning] if warning else list(state["notes"]),
        summary_source=origin,
    )
    return MarketBrief(
        mode="live_adzuna" if state["policy"].country else "offline_fixture",
        role=role,
        location=location,
        as_of=metrics.demand.as_of,
        summary_metric_ids=keys,
        summary=" ".join(sentences[k] for k in keys),
        insights=facts,
        recommendations=recommend(metrics, role),
        hiring_outlook=outlook(metrics.demand, metrics.retrieval_partial),
        run_notes=notes,
        sources=evidence(state, metrics),
    )
