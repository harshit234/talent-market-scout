"""Normalise job ads, enforce the requested scope and identify repeated evidence."""

import hashlib
import html
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .state import JobsQuery, Posting


def clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = html.unescape(re.sub(r"<[^>]*>", " ", value))
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", " ", text).split())


def words(value: str) -> list[str]:
    return re.findall(r"[\w]+(?:\+\+|#)?", value.casefold())


def area_tokens(value: str) -> set[str]:
    aliases = {
        "bengaluru": "bangalore",
        "tx": "texas",
        "ny": "new york",
        "ca": "california",
        "bombay": "mumbai",
        "uk": "gb",
    }
    value = re.sub(r"^all of | statewide$", "", value, flags=re.I)
    return {part for word in words(value) for part in aliases.get(word, word).split()}


def matches(posting: Posting, query: JobsQuery, now: datetime) -> bool:
    if not posting.posted_at or not posting.title or not posting.location:
        return False
    created = datetime.fromisoformat(posting.posted_at)
    if not now - timedelta(days=query.days) <= created <= now:
        return False
    role = set(words(query.title))
    area = area_tokens(query.location)
    return bool(
        role
        and area
        and role <= set(words(posting.title))
        and area <= area_tokens(posting.location)
    )


def number(value: object) -> float | None:
    if not isinstance(value, (str, float, int)) or isinstance(value, bool):
        return None
    try:
        amount = float(value)
    except (ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) and amount > 0 else None


def safe_link(value: object) -> str | None:
    link = clean(value)
    try:
        url = urlsplit(link)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
            return None
        if any(
            k.casefold() in {"app_id", "app_key", "api_key", "token"}
            for k, _ in parse_qsl(url.query, keep_blank_values=True)
        ):
            return None
    except ValueError:
        return None
    return None if any(c.isspace() for c in link) else link


def canonical(url: str) -> str:
    parts = urlsplit(url)
    params = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.casefold().startswith("utm_") and k.casefold() not in {"gclid", "fbclid"}
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", parts.netloc.casefold(), path, urlencode(params), ""))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def parse_posting(raw: Any) -> Posting | None:
    if not isinstance(raw, dict):
        return None
    title = clean(raw.get("title"))
    place = raw.get("location")
    if not isinstance(place, dict) or not title:
        return None
    areas = place.get("area")
    names = [clean(place.get("display_name"))]
    if isinstance(areas, list):
        names.extend(clean(a) for a in reversed(areas))
    location = ", ".join(
        dict.fromkeys(
            part.strip() for name in names for part in name.split(",") if part.strip()
        )
    )
    try:
        created = datetime.fromisoformat(clean(raw.get("created")))
        if created.tzinfo is None:
            return None
        created = created.astimezone(UTC)
    except (OverflowError, ValueError):
        return None
    if not location:
        return None
    company = raw.get("company")
    employer = clean(company.get("display_name")) if isinstance(company, dict) else ""
    url = safe_link(raw.get("redirect_url"))
    raw_id = raw.get("id")
    source_id = clean(str(raw_id)) if type(raw_id) in {str, int} else ""
    if source_id:
        identity = "adzuna:" + source_id
    elif url:
        identity = "url:" + digest(canonical(url))
    elif employer:
        fields = [employer, title, location, created.date().isoformat()]
        identity = "fingerprint:" + digest("|".join(s.casefold() for s in fields))
    else:
        return None

    low, high = number(raw.get("salary_min")), number(raw.get("salary_max"))
    if low and high and low > high:
        low = high = None
    predicted = {"1": True, "true": True, "0": False, "false": False}.get(
        str(raw.get("salary_is_predicted")).strip().casefold()
    )
    return Posting(
        source_id=identity,
        title=title,
        employer=employer or None,
        location=location,
        url=url,
        posted_at=created.isoformat(),
        description=clean(raw.get("description")) or None,
        salary_min=low,
        salary_max=high,
        salary_is_predicted=predicted,
        salary_currency=clean(raw.get("salary_currency")) or clean(raw.get("currency")) or None,
        salary_period=clean(raw.get("salary_period")) or None,
        contract_time=clean(raw.get("contract_time")) or None,
        weekly_hours=number(raw.get("weekly_hours")),
    )


class Seen:
    """Preserve first occurrence by provider ID or canonical link, including prior rounds."""

    def __init__(self, existing: tuple[Posting, ...]):
        self.ids: set[str] = set()
        self.links: set[str] = set()
        for posting in existing:
            self.add(posting)

    def add(self, posting: Posting) -> bool:
        link = canonical(posting.url) if posting.url else None
        new = posting.source_id not in self.ids and (link is None or link not in self.links)
        self.ids.add(posting.source_id)
        if link:
            self.links.add(link)
        return new
