"""Reproducible no-network workload. Time a compiled graph plus JSON and Markdown checks."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from statistics import median
from time import perf_counter
from typing import Any

from scout.graph import Workflow, build_graph
from scout.offline import OfflineSteps
from scout.render import markdown
from scout.report import MarketBrief
from scout.skills import MAX_BYTES, MAX_ROWS
from scout.state import FetchResult, Posting, RetrievalStats, RunPolicy

CUTOFF = datetime(2026, 7, 1, 12, tzinfo=UTC)
REQUEST = {"raw_request": "Data Analyst, Austin, Texas"}


def workload(size: int, *, long_text: bool = False) -> FetchResult:
    """One repeated ID, two spellings of Postgres and a known median in every case."""
    ads = []
    suffix = " 分析" * 1800 if long_text else " Analytics team." * 15
    for i in range(size):
        base = 50_000 + 100 * i
        text = "SQL, Postgres, PostgreSQL, Excel, " + ("Python, " if i % 2 == 0 else "")
        ads.append(
            Posting(
                source_id=f"stress:{i:06}",
                title="Data Analyst",
                location="Austin, Texas",
                employer=f"Employer {i % 47:02}",
                posted_at=(CUTOFF - timedelta(days=1 + i % 30)).isoformat(),
                description=text + suffix,
                salary_min=base - 500,
                salary_max=base + 500,
                salary_currency="USD",
                salary_period="annual",
                salary_is_predicted=False,
            )
        )
    stats = RetrievalStats(
        fetched_at=CUTOFF.isoformat(),
        pages=1,
        requests=0,
        raw=size + 1,
        invalid=0,
        excluded=0,
        duplicates=1,
        stop="target",
    )
    return FetchResult(postings=(*ads, ads[0]), stats=stats)


class CheckedSteps(OfflineSteps):
    def extract_skills(self, payload: str, repair: bool) -> object:
        if len(payload.encode()) > MAX_BYTES or len(json.loads(payload)) > MAX_ROWS:
            raise ValueError("Batch exceeded its payload budget")
        return super().extract_skills(payload, repair)


def exercise(graph: Workflow, size: int) -> tuple[str, int]:
    state = graph.invoke({"raw_request": REQUEST["raw_request"]})
    brief: MarketBrief = state["brief"]
    metrics = state["metrics"]
    ranks = {s.name: s.count for s in metrics.skills.ranking}
    expected = {"SQL": size, "Excel": size, "PostgreSQL": size, "Python": (size + 1) // 2}
    payload = brief.model_dump_json()
    if not (
        state["status"] == "brief_ready"
        and len(brief.sources) == size
        and metrics.pay.median == 50_000 + 50 * (size - 1)
        and ranks == expected
        and len(metrics.skills.reviewed_ids) == size
        and MarketBrief.model_validate_json(payload) == brief
        and markdown(brief).count("**Hiring outlook — ") == 1
    ):
        raise ValueError("Workload evidence mismatch")
    return payload, len(state["batches"])


def measure(size: int, repeats: int, long_text: bool) -> dict[str, Any]:
    source = workload(size, long_text=long_text)
    policy = RunPolicy(brief=True, target=size)
    graph = build_graph(CheckedSteps(results=(source,)), policy)
    expected, batches = exercise(graph, size)
    elapsed = []
    for _ in range(repeats):
        start = perf_counter()
        actual = exercise(graph, size)
        elapsed.append((perf_counter() - start) * 1000)
        if actual != (expected, batches):
            raise ValueError("Repeated runs produced different reports")
    return {
        "unique": size,
        "batches": batches,
        "long_text": long_text,
        "median_ms": round(median(elapsed), 1),
        "min_ms": round(min(elapsed), 1),
        "max_ms": round(max(elapsed), 1),
        "brief_bytes": len(expected.encode()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[50, 200, 201, 750, 1000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--long-text", action="store_true")
    args = parser.parse_args()
    if min(*args.sizes, args.repeats) < 1:
        parser.error("Use positive sizes and repeats")
    rows = [measure(n, args.repeats, args.long_text) for n in args.sizes]
    print(json.dumps({"repeats": args.repeats, "results": rows}, indent=2))


if __name__ == "__main__":
    main()
