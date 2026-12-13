"""Bounded extraction with row-level provenance. The model never sees a jobs tool here."""

import json
import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from typing import Literal, TypedDict

from langchain_core.exceptions import OutputParserException
from pydantic import Field

from .evidence import canonical_skill
from .provider import classify, retry_transient
from .state import BatchResult, Posting, Record, SkillMatch

STOP_CATEGORIES = frozenset(
    {"quota", "rate_limit", "permission", "authentication", "not_found"}
)
MAX_ROWS = 40
MAX_BYTES = 48_000
TITLE_LIMIT = 240
DESCRIPTION_LIMIT = 3200


class Excerpt(TypedDict):
    row: int
    title: str
    description: str


class Work(TypedDict):
    key: str
    ids: list[str]
    excerpts: list[Excerpt]
    truncated: list[str]


class RowSkills(Record):
    row: int
    skills: list[str] = Field(max_length=20)


class Extraction(Record):
    rows: list[RowSkills] = Field(max_length=MAX_ROWS)


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def partition(ads: Iterable[Posting]) -> list[Work]:
    """Count the serialized payload, including UTF-8 and escaped characters, before dispatch."""
    chunks: list[Work] = []
    size = 0
    for ad in ads:
        title, description = ad.title or "", ad.description or ""
        item = Excerpt(
            row=0, title=title[:TITLE_LIMIT], description=description[:DESCRIPTION_LIMIT]
        )
        # Reserve a comma and a second digit for rows 10..39.
        cost = len(encode(item).encode("utf-8")) + 2
        if not chunks or len(chunks[-1]["ids"]) >= MAX_ROWS or size + cost > MAX_BYTES:
            chunks.append(
                Work(key=f"batch-{len(chunks) + 1:04d}", ids=[], excerpts=[], truncated=[])
            )
            size = 2
        current = chunks[-1]
        item["row"] = len(current["ids"])
        current["ids"].append(ad.source_id)
        current["excerpts"].append(item)
        if item["title"] != title or item["description"] != description:
            current["truncated"].append(ad.source_id)
        size += cost
    return chunks


_BEFORE = re.compile(r"\b(?:no|without)(?:\s+(?:prior\s+)?experience\s+(?:in|with))?\s+$", re.I)
_AFTER = re.compile(
    r"\s+(?:experience\s+)?(?:(?:is|are)\s+)?(?:not\s+(?:required|needed|necessary)|optional)\b",
    re.I,
)


def negated(text: str, start: int, end: int) -> bool:
    # Only direct, local English cues. This cannot determine every skill requirement.
    return bool(_BEFORE.search(text, max(0, start - 60), start) or _AFTER.match(text, end))


@lru_cache(maxsize=512)
def whole_term(phrase: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\w+#])" + re.escape(phrase) + r"(?![\w+#])", re.I)


@lru_cache(maxsize=512)
def valid_phrase(text: str) -> bool:
    return text.isprintable() and text == text.strip() and any(c.isalpha() for c in text)


def valid_match(ad: Posting, match: SkillMatch) -> bool:
    """Re-check the entire term at the retained offset, including excerpt boundaries."""
    field = match.field
    text = getattr(ad, field) or ""
    limit = TITLE_LIMIT if field == "title" else DESCRIPTION_LIMIT
    start = match.start
    quote = match.quote
    end = start + len(quote)
    return (
        0 <= start < end <= limit
        and len(quote) <= 80
        and valid_phrase(quote)
        and text.startswith(quote, start)
        and match.skill == canonical_skill(quote)
        and whole_term(quote).match(text, start) is not None
        and not negated(text, start, end)
    )


def locate(source_id: str, row: Excerpt, phrase: str) -> SkillMatch | None:
    """Match whole terms, so SQL inside MySQL and C inside C++ cannot count."""
    phrase = phrase.strip()
    if not 0 < len(phrase) <= 80 or not valid_phrase(phrase):
        return None
    pattern = whole_term(phrase)
    fields: tuple[Literal["title", "description"], ...] = ("description", "title")
    for field in fields:
        limit = TITLE_LIMIT if field == "title" else DESCRIPTION_LIMIT
        for match in pattern.finditer(row[field]):
            # A clipped final token may just be the start of a longer word.
            if match.end() == limit:
                continue
            if negated(row[field], match.start(), match.end()):
                continue
            return SkillMatch(
                source_id=source_id,
                skill=canonical_skill(match[0]),
                field=field,
                start=match.start(),
                quote=match[0],
            )
    return None


def extract(work: Work, predict: Callable[[str, bool], object]) -> BatchResult:
    ids = work["ids"]
    excerpts = work["excerpts"]
    payload = encode(excerpts)
    error: Literal["invalid_output", "provider_error"] = "invalid_output"
    repair = False
    failure = None
    for attempt in (1, 2):
        try:
            output = Extraction.model_validate(predict(payload, repair))
            if sorted(row.row for row in output.rows) != list(range(len(ids))):
                repair = True
                continue
        except (ValueError, OutputParserException):
            repair = True
            continue
        except Exception as exc:
            # SDK errors can include the prompt and private URLs.
            category = classify(exc)
            if retry_transient(category, attempt):
                continue
            failure = category
            error = "provider_error"
            break
        matches: list[SkillMatch] = []
        rejected = 0
        for row in sorted(output.rows, key=lambda r: r.row):
            seen = set()
            for skill in row.skills:
                match = locate(ids[row.row], excerpts[row.row], skill)
                if not match:
                    rejected += 1
                    continue
                key = match.skill.casefold()
                if key not in seen:
                    seen.add(key)
                    matches.append(match)
        return BatchResult(
            posting_ids=ids,
            matches=matches,
            attempts=attempt,
            truncated_ids=work["truncated"],
            rejected=rejected,
        )
    return BatchResult(
        posting_ids=ids,
        matches=[],
        attempts=attempt,
        truncated_ids=work["truncated"],
        error=error,
        failure_category=failure,
    )


def extract_group(
    chunks: list[Work], predict: Callable[[str, bool], object]
) -> dict[str, BatchResult]:
    """One Send worker. Permanent access and quota errors stop calls in this queue."""
    results = {}
    blocked = None
    for work in chunks:
        if blocked:
            batch = BatchResult(
                posting_ids=work["ids"],
                matches=[],
                attempts=0,
                truncated_ids=work["truncated"],
                error="provider_error",
                failure_category=blocked,
            )
        else:
            batch = extract(work, predict)
            if batch.failure_category in STOP_CATEGORIES:
                blocked = batch.failure_category
        results[work["key"]] = batch
    return results
