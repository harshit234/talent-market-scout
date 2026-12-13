"""Report wording shared by the metrics compiler and the source-based readback check."""


def volume(total: int, partial: bool, role: str, location: str) -> str:
    sample = "partial sample" if partial else "sample"
    noun = "posting" if total == 1 else "postings"
    return f"The {sample} covers {total} unique {noun} for {role} in {location}."


def recent(count: int, dated: int) -> str:
    if not dated:
        return "Posting dates were insufficient to measure recent activity."
    share = round(100 * count / dated, 2)
    return f"Of {dated} dated ads, {count} appeared in the last seven days ({share:g}%)."


def employer(name: str, count: int, identified: int) -> str:
    return f"{name} accounted for {count} of {identified} ads with a named employer."


def disclosure(count: int, total: int) -> str:
    share = round(100 * count / total, 2)
    return f"Pay was disclosed in {count} of {total} ads ({share:g}%)."


def amount(value: float) -> str:
    return f"{value:,.2f}".removesuffix(".00")


def salary(currency: str, count: int, values: tuple[float, float, float] | None) -> str:
    if not values:
        return f"No ad supported a comparable annual figure in {currency}."
    low, median, high = values
    if count == 1:
        return f"The only comparable annual figure was {currency} {amount(median)}."
    return (
        f"Across {count} comparable ads, median annual pay was {currency} "
        f"{amount(median)}, with the middle 50% between {amount(low)} and {amount(high)}."
    )


def guidance(currency: str, band: tuple[float, float, float] | None) -> str:
    if not band:
        return (
            "Confirm the budget before publishing a salary range. "
            "Fewer than five ads had comparable pay."
        )
    low, _, high = band
    return (
        f"Use {currency} {amount(low)} to {amount(high)} annually "
        "as a starting range. Check it against the role’s seniority and budget."
    )


def skill(name: str, count: int, reviewed: int) -> str:
    return f"{name} appeared in {count} of {reviewed} ads reviewed for skills."


def missing_skills(reviewed: int) -> str:
    return (
        "No skill mentions could be verified in the reviewed excerpts."
        if reviewed
        else "Skill extraction was unavailable for this sample."
    )


def reason(eligible: int, total: int, active: int, assumption: bool) -> str:
    if assumption:
        threshold = "30 qualifying ads" if eligible < 30 else "80% coverage"
        return (
            f"Planning assumption. {eligible} of {total} ads have a date and named "
            f"employer, below the minimum of {threshold}."
        )
    return (
        f"Among {eligible} dated ads with named employers, {active} distinct "
        f"{'employer' if active == 1 else 'employers'} posted in the last seven days."
    )


NO_EMPLOYERS = "No usable employer names were available."
