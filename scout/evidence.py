"""Pure evidence rules shared by analysis, brief generation and JSON validation."""

from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from statistics import quantiles
from typing import Literal

Confidence = Literal["Low", "Medium", "High"]
Label = Literal["Favourable", "Competitive", "Hard to fill"]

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


def employer_key(name: str | None) -> str:
    key = " ".join((name or "").split()).casefold()
    return "" if key in UNKNOWN else key


def recency(posted: str | None, as_of: datetime | None) -> bool | None:
    date = timestamp(posted)
    if not date or not as_of or date > as_of:
        return None
    return as_of - date <= timedelta(days=7)


def money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def quartiles(amounts: list[float]) -> tuple[float, float, float] | None:
    """Interpolate at (n - 1) * p over all comparable ads, rounding to cents."""
    values = [Decimal(str(value)) for value in amounts]
    if not values:
        return None
    if len(values) == 1:
        return (money(values[0]),) * 3
    p25, median, p75 = map(money, quantiles(values, n=4, method="inclusive"))
    return p25, median, p75


def confidence(support: int, usable: int, total: int, partial: bool) -> Confidence:
    """Apply a single downgrade even when both coverage conditions hold."""
    levels: tuple[Confidence, ...] = ("Low", "Medium", "High")
    level = 2 if support >= 30 else 1 if support >= 10 else 0
    return levels[max(0, level - int(partial or 2 * usable < total))]


def outlook_rule(eligible: int, total: int, active_employers: int) -> tuple[Label, bool]:
    if eligible < 30 or eligible * 100 < 80 * total:
        return "Competitive", True
    if active_employers >= 15:
        return "Hard to fill", False
    if active_employers >= 5:
        return "Competitive", False
    return "Favourable", False


ALIASES = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "postgre sql": "PostgreSQL",
    "sql": "SQL",
    "ms sql server": "SQL Server",
    "microsoft sql server": "SQL Server",
    "sql server": "SQL Server",
    "python": "Python",
    "ms excel": "Excel",
    "excel": "Excel",
    "microsoft excel": "Excel",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "microsoft power bi": "Power BI",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "aws": "AWS",
    "amazon web services": "AWS",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "c++": "C++",
    "c#": "C#",
}


@lru_cache(maxsize=512)
def canonical_skill(name: str) -> str:
    return ALIASES.get(" ".join(name.casefold().split()), name)
