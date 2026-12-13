"""Bounded Adzuna search. Neither raw requests nor provider errors enter graph state."""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import SecretStr
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt

from .listings import Seen, matches, parse_posting
from .state import FetchResult, JobsQuery, Market, Posting, RetrievalStats, StopReason

MAX_PAGES = 5
PAGE_SIZE = 50


class _Failure(Exception):
    """Only static messages or status codes. An HTTP exception may contain the API key."""


class _Retryable(_Failure):
    def __init__(self, message: str, delay: float = 0.5):
        super().__init__(message)
        self.delay = delay


class _HideAdzunaURL(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "api.adzuna.com" not in record.getMessage().casefold()


# HTTPX normally logs its full request URL at INFO, including query credentials.
logging.getLogger("httpx").addFilter(_HideAdzunaURL())


class Adzuna:
    def __init__(
        self,
        client: httpx.Client,
        country: Market,
        app_id: SecretStr,
        app_key: SecretStr,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.client, self.country = client, country
        self._id, self._key = app_id, app_key
        self.sleep, self.clock = sleep, clock

    def _page(self, query: JobsQuery, page: int) -> list[Any]:
        params = {
            "app_id": self._id.get_secret_value(),
            "app_key": self._key.get_secret_value(),
            "what": query.title,
            "where": query.location,
            "max_days_old": str(query.days),
            "results_per_page": str(PAGE_SIZE),
            "content-type": "application/json",
        }
        if query.order == "date":
            params["sort_by"] = "date"
        try:
            response = self.client.get(
                f"https://api.adzuna.com/v1/api/jobs/{self.country}/search/{page}",
                params=params,
                timeout=10.0,
                follow_redirects=False,
            )
        except httpx.RequestError:
            raise _Retryable("Adzuna connection failed or timed out.") from None
        code = response.status_code
        if code == 429 or code in {408, 500, 502, 503, 504}:
            delay = response.headers.get("Retry-After")
            if delay is not None and (
                not delay.isdecimal() or len(delay) > 2 or int(delay) > 5
            ):
                raise _Failure(f"Adzuna HTTP {code}. Retry later.")
            raise _Retryable(f"Adzuna HTTP {code}.", float(delay) if delay else 0.5)
        if code != 200:
            raise _Failure(f"Adzuna HTTP {code}.")
        try:
            data = response.json()
        except (ValueError, RecursionError):
            raise _Failure("Adzuna returned invalid JSON.") from None
        rows = data.get("results") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise _Failure("Adzuna response is missing a results list.")
        if len(rows) > PAGE_SIZE:
            raise _Failure("Adzuna returned more rows than the requested page size.")
        return rows

    def search(
        self, query: JobsQuery, target: int, existing: tuple[Posting, ...]
    ) -> FetchResult:
        now = self.clock()
        seen = Seen(existing)
        kept: list[Posting] = []
        raw = invalid = excluded = duplicates = pages = calls = 0
        error = None
        stop: StopReason = "page_limit"
        try:
            for page in range(1, MAX_PAGES + 1):
                retry = Retrying(
                    stop=stop_after_attempt(2),
                    reraise=True,
                    retry=retry_if_exception_type(_Retryable),
                    sleep=self.sleep,
                    wait=lambda state: getattr(
                        state.outcome.exception() if state.outcome else None, "delay", 0.5
                    ),
                )
                for attempt in retry:
                    with attempt:
                        calls += 1
                        rows = self._page(query, page)
                pages += 1
                previous_invalid = invalid
                raw += len(rows)
                for row in rows:
                    ad = parse_posting(row)
                    if ad is None:
                        invalid += 1
                    elif not matches(ad, query, now):
                        excluded += 1
                    elif not seen.add(ad):
                        duplicates += 1
                    else:
                        kept.append(ad)
                if rows and invalid - previous_invalid == len(rows):
                    raise _Failure("No usable records in the Adzuna response.")
                if len(kept) + len(existing) >= target:
                    stop = "target"
                    break
                if len(rows) < PAGE_SIZE:
                    stop = "exhausted"
                    break
        except _Failure as exc:
            error, stop = str(exc), "error"
        stats = RetrievalStats(
            fetched_at=now.isoformat(),
            pages=pages,
            requests=calls,
            raw=raw,
            invalid=invalid,
            excluded=excluded,
            duplicates=duplicates,
            stop=stop,
        )
        return FetchResult(postings=tuple(kept), stats=stats, error=error)
