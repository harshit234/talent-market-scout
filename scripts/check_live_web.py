"""Exercise browser API approval, retrieval, readback and downloads on one live page."""

import logging
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from scout import adzuna
from scout.render import markdown
from scout.report import MarketBrief
from scout.web import create_app


def check(folder: Path) -> tuple[str, int, int, bool]:
    with TestClient(
        create_app(folder), base_url="http://localhost", headers={"X-Scout": "1"}
    ) as browser:
        if not browser.get("/api/workspace").json()["live"]:
            return "missing_configuration", 0, 0, False
        plan = browser.post(
            "/api/runs",
            json={"request": "Data Analyst, Bangalore", "country": "in", "review": True},
        ).json()
        if plan["status"] != "review_required" or plan["search_count"]:
            return "review_error", 0, 0, False
        path = "/api/runs/" + plan["thread_id"]
        approval = {
            "interrupt_id": plan["interrupt_id"],
            "reply": {"action": "edit", "target": 1},
        }
        done = browser.post(path + "/resume", json=approval).json()
        if not done.get("brief"):
            return "brief_unavailable", 0, 0, False
        report = MarketBrief.model_validate_json(browser.get(path + "/brief.json").content)
        matches = (
            done["status"] == "brief_ready"
            and report.mode == "live_adzuna"
            and report.run_notes.review == "edit"
            and report.run_notes.target == 1
            and report.model_dump(mode="json") == done["brief"]
            and browser.get(path).json()["brief"] == done["brief"]
            and markdown(report) == browser.get(path + "/brief.md").text
            and all(s.url for s in report.sources)
            and browser.post(path + "/resume", json=approval).status_code == 409
        )
        return (
            report.run_notes.summary_source,
            len(report.sources),
            report.run_notes.skill_rows_reviewed,
            matches,
        )


def main() -> int:
    logging.disable(logging.CRITICAL)
    adzuna.MAX_PAGES = 1
    try:
        with (
            TemporaryDirectory() as folder,
            open(os.devnull, "w") as sink,
            redirect_stdout(sink),
            redirect_stderr(sink),
        ):
            source, count, reviewed, passed = check(Path(folder))
        print("Web check", source, "sources", count, "reviewed", reviewed, "verified", passed)
        return 0 if passed else 1
    except Exception:
        print("Web check failed. Provider details withheld.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
