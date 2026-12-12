"""Trace advertised compensation without imputing pay from a job's country or scale."""

import math
import re
from decimal import ROUND_HALF_UP, Decimal
from statistics import quantiles

from .state import Compensation, PayObservation, Posting

MARKET_CURRENCY = {"in": "INR", "gb": "GBP", "us": "USD"}
PERIODS = {
    "annual": "annual",
    "annually": "annual",
    "year": "annual",
    "yearly": "annual",
    "annum": "annual",
    "pa": "annual",
    "month": "monthly",
    "monthly": "monthly",
    "hour": "hourly",
    "hourly": "hourly",
    "hr": "hourly",
    "week": "weekly",
    "weekly": "weekly",
}
SCALE = {"": 1, "k": 1000, "lpa": 100_000}
SYMBOL = {"₹": "INR", "£": "GBP", "$": "USD"}

# Adzuna bounds don't always include a period. Accept a labelled, self-contained
# salary expression from the snippet. Never infer a unit from the size of a number.
_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d{1,12})(?:\.\d{1,2})?"
_MONEY = r"(?:[A-Z]{3}|[₹£$])"
_SALARY = re.compile(
    rf"\b(?:base salary|salary|pay|compensation|ctc|hourly rate)\s*(?:is\b)?\s*[:=-]?\s*"
    rf"(?P<currency>{_MONEY})?\s*(?P<low>{_AMOUNT})\s*(?P<scale>k)?"
    rf"(?:\s*(?:[-–—]|to)\s*(?P<second>{_MONEY})?\s*(?P<high>{_AMOUNT})\s*(?P<end>k)?)?"
    r"\s*(?:(?:per\s+|/|a\s+)\s*)?"
    r"(?P<unit>yearly|year|annum|annually|annual|pa|monthly|month|weekly|week|hourly|hour|hr|lpa)"
    r"\b(?!\s*(?:[-–—]|to\b|\+))",
    re.IGNORECASE,
)


def currency_code(raw: str) -> str:
    return SYMBOL.get(raw, raw.upper())


def advertised(text: str) -> tuple[str, str, float, float, str] | None:
    found = list(_SALARY.finditer(text))
    if len(found) != 1:
        return None
    m = found[0]
    unit = m["unit"].lower()
    currency = currency_code(m["currency"] or "")
    if unit == "lpa":
        if currency not in ("", "INR") or m["scale"] or m["end"]:
            return None
        currency = "INR"
    if not currency or (m["second"] and currency_code(m["second"]) != currency):
        return None
    if m["high"] and bool(m["scale"]) != bool(m["end"]):
        return None
    scale = SCALE["lpa" if unit == "lpa" else (m["scale"] or "").lower()]
    low = float(m["low"].replace(",", "")) * scale
    high = float((m["high"] or m["low"]).replace(",", "")) * scale
    return currency, PERIODS.get(unit, "annual"), low, high, m[0]


def money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def observation(ad: Posting, target: str) -> PayObservation:
    source = ad.source_id
    if ad.salary_is_predicted is True:
        return PayObservation(source_id=source, disclosed=False, exclusion="predicted")
    low, high = ad.salary_min, ad.salary_max
    currency = currency_code(ad.salary_currency or "")
    period = PERIODS.get((ad.salary_period or "").lower())
    stated = ad.salary_is_predicted is False and any(
        v is not None and math.isfinite(v) and v > 0 for v in (low, high)
    )
    quote = None
    if not (stated and currency and period and low and high):
        parsed = advertised(ad.description or "")
        if parsed:
            currency, period, low, high, quote = parsed
            stated = True
    if not stated:
        reason = "missing" if low is high is None else "unverified"
        return PayObservation(source_id=source, disclosed=False, exclusion=reason)
    evidence = PayObservation(
        source_id=source,
        disclosed=True,
        currency=currency or None,
        period=period,
        minimum=low,
        maximum=high,
        quote=quote,
    )

    def skip(reason: str) -> PayObservation:
        return evidence.model_copy(update={"exclusion": reason})

    if low is None or high is None:
        return skip("open_range")
    if not (0 < low <= high < 1e15):
        return skip("invalid_range")
    if not currency or not period:
        return skip("missing_units")
    if currency != target:
        return skip("other_currency")
    assumed = False
    if period == "hourly":
        full_time = (ad.contract_time or "").casefold().replace("-", "_").replace(" ", "_")
        if full_time != "full_time":
            return skip("unverified_full_time")
        assumed = ad.weekly_hours is None
        hours = 40.0 if ad.weekly_hours is None else ad.weekly_hours
        if not 0 < hours <= 168:
            return skip("invalid_hours")
        factor = hours * 52
    else:
        factor = {"annual": 1.0, "monthly": 12.0, "weekly": 52.0}[period]
    midpoint = (Decimal(str(low)) + Decimal(str(high))) * Decimal(str(factor)) / 2
    return evidence.model_copy(
        update={
            "multiplier": factor,
            "hours_assumed": assumed,
            "annual_midpoint": money(midpoint),
        }
    )


def compensation(ads: list[Posting], currency: str) -> Compensation:
    records = [observation(ad, currency) for ad in ads]
    disclosed = [r.source_id for r in records if r.disclosed]
    comparable = [r.source_id for r in records if r.annual_midpoint is not None]
    values = [Decimal(str(r.annual_midpoint)) for r in records if r.annual_midpoint is not None]
    # Inclusive linear interpolation at (n - 1) * p, globally across all ads.
    p25 = median = p75 = None
    if len(values) == 1:
        p25 = median = p75 = money(values[0])
    elif values:
        p25, median, p75 = map(money, quantiles(values, n=4, method="inclusive"))
    return Compensation(
        currency=currency,
        disclosed_ids=disclosed,
        comparable_ids=comparable,
        disclosure_pct=round(100 * len(disclosed) / len(ads), 2),
        comparable_pct=round(100 * len(comparable) / len(ads), 2),
        p25=p25,
        median=median,
        p75=p75,
        observations=records,
    )
