"""Run two fixed public research examples. Never export checkpoints or ad descriptions."""

import argparse
import contextlib
import json
import logging
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from scout import adzuna
from scout.live import REQUIRED, live_steps
from scout.render import export
from scout.report import MarketBrief
from scout.sessions import Sessions, Turn
from scout.state import Market, RunPolicy

CASES: dict[str, tuple[Market, str, dict[str, object]]] = {
    "clear": ("gb", "Data Analyst, London", {}),
    "clarified": (
        "us",
        "Engineer, Texas",
        {"role": "Data Engineer", "location": "Austin, Texas"},
    ),
}


def snapshot(turn: Turn) -> MarketBrief:
    """Publish only provider links without tracking parameters or fragments."""
    if not turn.brief or turn.brief.mode != "live_adzuna":
        raise ValueError("A live, verified brief is required")
    report = turn.brief.model_copy(deep=True)
    for i, source in enumerate(report.sources):
        link = urlsplit(source.url or "")
        if link.netloc not in {
            "www.adzuna.co.uk",
            "www.adzuna.com",
            "adzuna.co.uk",
            "adzuna.com",
        }:
            raise ValueError("Check source domain before publication")
        if link.scheme not in {"https", "http"} or not link.path.startswith("/"):
            raise ValueError("Check the source link")
        url = link._replace(scheme="https", query="", fragment="").geturl()
        report.sources[i] = source.model_copy(update={"url": url})
    return MarketBrief.model_validate_json(report.model_dump_json())


def capture(name: str, folder: Path) -> str:
    country, raw, answers = CASES[name]
    with (
        TemporaryDirectory() as tmp,
        live_steps(country) as steps,
        patch.object(adzuna, "MAX_PAGES", 1),
    ):
        db = Path(tmp) / "sample.sqlite"
        turn = Sessions(db, steps).start(raw, policy=RunPolicy(target=30, brief=True))
        stages = [turn.status]
        if answers:
            if (
                turn.searches
                or turn.status != "clarification_required"
                or not turn.interrupt_id
            ):
                raise ValueError("Expected a pause before search")
            turn = Sessions(db, steps).resume(turn.thread_id, turn.interrupt_id, answers)
            stages.append(turn.status)
        if not turn.brief:
            return f"{name} stopped at {turn.status}"
        report = snapshot(turn)
        if bool(report.run_notes.questions) != bool(answers):
            raise ValueError("Clarification history mismatch")
        trace = {
            "source": "The Adzuna API",
            "source_url": "https://www.adzuna.co.uk/"
            if country == "gb"
            else "https://www.adzuna.com/",
            "country": country,
            "request": raw,
            "statuses": stages,
            "questions": [q.model_dump() for q in report.run_notes.questions],
            "searches_before_reply": 0 if answers else None,
            "searches": [a.model_dump(mode="json") for a in turn.searches],
            "batch_sizes": [len(batch.posting_ids) for batch in turn.batches.values()],
        }
        record = json.dumps(trace, indent=2, ensure_ascii=False) + "\n"
        if any(os.environ[k] in record + report.model_dump_json() for k in REQUIRED):
            raise ValueError("Refusing unsafe export")
        export(report, folder)
        (folder / "run.json").write_text(record, encoding="utf-8")
        reviewed = report.run_notes.skill_rows_reviewed
        return f"{name} {turn.status} sources {len(report.sources)} reviewed {reviewed}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--case", choices=CASES)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    failed = False
    for name in [args.case] if args.case else CASES:
        try:
            with (
                open(os.devnull, "w") as sink,
                contextlib.redirect_stderr(sink),
                contextlib.redirect_stdout(sink),
            ):
                result = capture(name, args.dest / name)
        except Exception as exc:
            result = f"{name} stopped at {type(exc).__name__}"
        print(result)
        failed |= "stopped at" in result
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
