"""One small, live Sprint 4 check. Never write the provider response to public logs."""

import contextlib
import logging
import os
import sys
from collections.abc import Callable
from typing import cast

from scout import adzuna
from scout.graph import build_graph
from scout.live import REQUIRED, live_steps
from scout.provider import CATEGORIES
from scout.state import RunPolicy, ScoutState


def report(state: ScoutState) -> bool:
    metrics = state["metrics"]
    print("Status", state["status"])
    for category in sorted(CATEGORIES):
        if f"Gemini selection failed ({category})." in state["notes"]:
            print("Provider selection", category)
        failed = sum(b.failure_category == category for b in state["batches"].values())
        if failed:
            print("Provider extraction", category, failed)
    if not metrics:
        print("No analysable sample. Searches attempted", len(state["attempts"]))
        return False
    batches = list(state["batches"].values())
    skills, demand, pay = metrics.skills, metrics.demand, metrics.pay
    print(
        "Sample", demand.count, "dated", len(demand.dated_ids), "recent", len(demand.recent_ids)
    )
    print(
        "Employers",
        len(demand.employers),
        "pay disclosed",
        len(pay.disclosed_ids),
        "comparable",
        len(pay.comparable_ids),
    )
    print("Batches", len(batches), "sizes", [len(b.posting_ids) for b in batches])
    print(
        "Extraction calls",
        sum(b.attempts for b in batches),
        "provider errors",
        sum(b.error == "provider_error" for b in batches),
        "invalid batches",
        sum(b.error == "invalid_output" for b in batches),
    )
    print(
        "Reviewed",
        len(skills.reviewed_ids),
        "distinct skills",
        len(skills.ranking),
        "unsupported mentions dropped",
        sum(b.rejected for b in batches),
    )
    # Fixed labels only. Never print arbitrary model output, listing text or identifiers.
    if skills.failed_ids:
        return False
    counts = {row.name: row.count for row in skills.ranking}
    for name in ("SQL", "Python", "Excel", "Power BI"):
        print("Verified mentions", name, counts.get(name, 0))
    return (
        state["status"] in ("analysed", "brief_ready")
        and demand.count == len(skills.reviewed_ids) == len(state["postings"])
        and bool(skills.ranking)
        and all(1 <= len(b.posting_ids) <= 40 for b in batches)
        and set(pay.comparable_ids) <= set(pay.disclosed_ids) <= set(demand.posting_ids)
    )


def run_check(policy: RunPolicy, check: Callable[[ScoutState], bool]) -> int:
    logging.disable(logging.CRITICAL)
    if any(not os.getenv(key, "").strip() for key in REQUIRED):
        print("Missing provider settings")
        return 1
    adzuna.MAX_PAGES = 1
    try:
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
            live_steps("in") as steps,
        ):
            result = build_graph(steps, policy).invoke(
                {"raw_request": "Data Analyst, Bangalore"}
            )
        return 0 if check(cast(ScoutState, result)) else 1
    except Exception:
        print("Provider setup or analysis failed. Details suppressed for privacy.")
        return 1


def main() -> int:
    return run_check(RunPolicy(target=1, analyse=True), report)


if __name__ == "__main__":
    sys.exit(main())
