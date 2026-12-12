"""Merge by posting ID and compute global metrics in Python, independently of batch order."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from .pay import compensation
from .skills import canonical_skill
from .state import BatchResult, Demand, Frequency, MarketMetrics, Posting, Skills

UNKNOWN = {
    "unknown",
    "n/a",
    "confidential",
    "undisclosed",
    "not disclosed",
    "company confidential",
}


def timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value)
        return date.astimezone(UTC) if date.tzinfo else None
    except (ValueError, OverflowError):
        return None


def frequencies(pairs: Iterable[tuple[str, str]]) -> list[Frequency]:
    names: dict[str, str] = {}
    groups: dict[str, set[str]] = {}
    for label, source_id in pairs:
        name = " ".join(label.split())
        key = name.casefold()
        names.setdefault(key, name)
        groups.setdefault(key, set()).add(source_id)
    return [
        Frequency(name=names[k], count=len(groups[k]), posting_ids=sorted(groups[k]))
        for k in sorted(groups, key=lambda k: (-len(groups[k]), k))
    ]


def demand(ads: list[Posting], as_of: datetime | None) -> Demand:
    dated, recent, unknown, employers = [], [], [], []
    for ad in ads:
        date = timestamp(ad.posted_at)
        if date and as_of and date <= as_of:
            dated.append(ad.source_id)
            if as_of - date <= timedelta(days=7):
                recent.append(ad.source_id)
        if (
            ad.employer
            and ad.employer.strip()
            and ad.employer.strip().casefold() not in UNKNOWN
        ):
            employers.append((ad.employer, ad.source_id))
        else:
            unknown.append(ad.source_id)
    return Demand(
        count=len(ads),
        posting_ids=[ad.source_id for ad in ads],
        as_of=as_of.isoformat() if as_of else None,
        dated_ids=dated,
        recent_ids=recent,
        recent_pct=round(100 * len(recent) / len(dated), 2) if dated else None,
        employers=frequencies(employers),
        unidentified_employer_ids=unknown,
    )


def aggregate(
    postings: dict[str, Posting],
    batches: dict[str, BatchResult],
    *,
    currency: str,
    as_of: datetime | None,
    partial: bool,
) -> MarketMetrics:
    if not postings or any(key != ad.source_id for key, ad in postings.items()):
        raise ValueError("Expected a nonempty sample indexed by source ID")
    ads = [postings[key] for key in sorted(postings)]
    reviewed, failed, mentions = [], [], []
    for key in sorted(batches):
        batch = batches[key]
        if batch.error:
            failed.extend(batch.posting_ids)
            continue
        reviewed.extend(batch.posting_ids)
        for match in batch.matches:
            if match.source_id not in batch.posting_ids:
                raise ValueError("Skill references a posting outside its batch")
            ad = postings.get(match.source_id)
            if ad is None:
                raise ValueError("Skill references unknown posting")
            text = getattr(ad, match.field) or ""
            if (
                match.start < 0
                or not text.startswith(match.quote, match.start)
                or match.skill != canonical_skill(match.quote)
            ):
                raise ValueError("Unverifiable skill match")
            mentions.append((match.skill, match.source_id))
    if sorted(reviewed + failed) != sorted(postings):
        raise ValueError("Every posting must occur in exactly one batch")
    return MarketMetrics(
        retrieval_partial=partial,
        demand=demand(ads, as_of),
        pay=compensation(ads, currency),
        skills=Skills(
            reviewed_ids=sorted(reviewed),
            failed_ids=sorted(failed),
            coverage_pct=round(100 * len(reviewed) / len(ads), 2),
            ranking=frequencies(mentions),
        ),
    )
