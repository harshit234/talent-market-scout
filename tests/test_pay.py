"""Synthetic pay observations test the calculation separately from language models."""

import pytest

from scout.listings import parse_posting
from scout.offline import analysis_fixture
from scout.pay import advertised, compensation, observation
from scout.state import Posting


def pay(i=1, **changes):
    fields = dict(
        source_id=str(i),
        salary_min=70_000,
        salary_max=90_000,
        salary_is_predicted=False,
        salary_currency="USD",
        salary_period="annual",
    )
    return Posting(**{**fields, **changes})


def test_architecture_example():
    metrics = compensation(list(analysis_fixture().postings), "USD")
    assert metrics.disclosure_pct == metrics.comparable_pct == 50
    assert (
        metrics.disclosed_ids
        == metrics.comparable_ids
        == [f"fixture:0{i}" for i in range(1, 6)]
    )
    assert (metrics.p25, metrics.median, metrics.p75) == (80_000, 90_000, 100_000)
    assert metrics.observations[5].exclusion == "predicted"


@pytest.mark.parametrize(
    "fields, reason, disclosed",
    [
        ({"salary_is_predicted": True}, "predicted", False),
        ({"salary_is_predicted": None}, "unverified", False),
        ({"salary_min": None, "salary_max": None}, "missing", False),
        ({"salary_max": None}, "open_range", True),
        ({"salary_min": None}, "open_range", True),
        ({"salary_min": 100_000}, "invalid_range", True),
        ({"salary_min": 0}, "invalid_range", True),
        ({"salary_period": None}, "missing_units", True),
        ({"salary_period": "daily"}, "missing_units", True),
        ({"salary_currency": None}, "missing_units", True),
        ({"salary_currency": "EUR"}, "other_currency", True),
        ({"salary_period": "hourly"}, "unverified_full_time", True),
        (
            {"salary_period": "hourly", "contract_time": "part_time"},
            "unverified_full_time",
            True,
        ),
        (
            {"salary_period": "hourly", "contract_time": "full_time", "weekly_hours": 200},
            "invalid_hours",
            True,
        ),
    ],
)
def test_exclusion_details(fields, reason, disclosed):
    obs = observation(pay(**fields), "USD")
    assert obs.exclusion == reason and obs.disclosed is disclosed
    assert obs.annual_midpoint is None


@pytest.mark.parametrize(
    "period,low,high,hours,factor,expected",
    [
        ("annual", 80_000, 80_000, None, 1, 80_000),
        ("monthly", 6000, 8000, None, 12, 84_000),
        ("week", 1000, 2000, None, 52, 78_000),
        ("hour", 40, 50, 37.5, 1950, 87750),
        ("hourly", 40, 50, None, 2080, 93600),
    ],
)
def test_mixed_pay_periods(period, low, high, hours, factor, expected):
    ad = pay(
        salary_period=period,
        salary_min=low,
        salary_max=high,
        contract_time="full-time",
        weekly_hours=hours,
    )
    obs = observation(ad, "USD")
    assert obs.multiplier == factor and obs.annual_midpoint == expected
    assert obs.hours_assumed == (period == "hourly" and hours is None)


@pytest.mark.parametrize(
    "text,code,value",
    [
        ("Salary: ₹9,00,000 per annum", "INR", 900_000),
        ("CTC 8–12 LPA", "INR", 1_000_000),
        ("Salary: INR 10.5 LPA", "INR", 1_050_000),
        ("Salary: INR 40000/month", "INR", 480_000),
        ("Base salary $70K to $90K per year", "USD", 80_000),
        ("Compensation £90000 annually", "GBP", 90_000),
        ("Pay: £25/hour", "GBP", 52_000),
    ],
)
def test_salary_excerpt_is_traceable_when_source_lacks_units(text, code, value):
    ad = Posting(
        source_id="x", description=f"Join us. {text}. Remote.", contract_time="full_time"
    )
    obs = observation(ad, code)
    assert obs.quote == text and obs.disclosed and obs.annual_midpoint == value


@pytest.mark.parametrize(
    "text",
    [
        "Bonus $80,000 per year",
        "Pay $20",
        "Salary up to $90k per year",
        "Salary: $10-£20 per hour",
        "Salary: 80,000 annual",
        "Salary: $90k - 100 annual",
        "Salary: £50 per hour. Pay: £70 hourly",
        "Salary: $40/hour - $70/hour",
        "Salary: 9,000 projects per year",
        "Salary: USD 9 LPA",
    ],
)
def test_ambiguous_text_is_not_a_fixed_salary(text):
    assert advertised(text) is None


def test_predicted_values_cannot_be_reintroduced_by_description():
    ad = pay(salary_is_predicted=True, description="Salary: USD 75000 annual")
    assert observation(ad, "USD").annual_midpoint is None


def test_zero_and_one_comparable_record():
    ads = [
        pay(1, salary_max=None),
        pay(2, salary_is_predicted=True),
        pay(3, salary_currency="EUR"),
    ]
    m = compensation(ads, "USD")
    assert m.disclosure_pct == 66.67 and m.comparable_pct == 0
    assert m.p25 is m.median is m.p75 is None
    single = compensation(ads + [pay(4)], "USD")
    assert single.comparable_ids == ["4"]
    assert single.p25 == single.median == single.p75 == 80_000


def test_linear_interpolation_and_rounded_midpoints():
    m = compensation(
        [pay(1, salary_min=10, salary_max=10.01), pay(2, salary_min=20, salary_max=20.01)],
        "USD",
    )
    assert (m.p25, m.median, m.p75) == (12.51, 15.01, 17.51)


def test_provider_units_flow_to_pay_without_guessing():
    row = {
        "id": "x",
        "created": "2026-07-01T00:00:00Z",
        "title": "Nurse",
        "location": {"display_name": "Boston"},
        "salary_min": 40,
        "salary_max": "50",
        "salary_is_predicted": "0",
        "contract_time": "full_time",
        "weekly_hours": "36",
    }
    assert observation(parse_posting(row), "USD").exclusion == "missing_units"
    normalized = parse_posting({**row, "salary_currency": "usd", "salary_period": "hourly"})
    assert observation(normalized, "USD").annual_midpoint == 45 * 36 * 52
