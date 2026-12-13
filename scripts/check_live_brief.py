"""Verify a single live brief, retaining only aggregate diagnostics in Actions."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from scout.provider import CATEGORIES
from scout.render import export, markdown
from scout.report import MarketBrief
from scout.state import RunPolicy, ScoutState
from scripts.check_live_analysis import report, run_check


def verify(state: ScoutState) -> bool:
    analysis_ok = report(state)
    brief = state["brief"]
    if not brief:
        return False
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        export(brief, folder)
        restored = MarketBrief.model_validate_json((folder / "brief.json").read_bytes())
        text = (folder / "brief.md").read_text(encoding="utf-8")
    for category in sorted(CATEGORIES | {"invalid_output", "invalid_keys"}):
        if f"Summary selection failed ({category})." in brief.run_notes.warnings:
            print("Provider summary", category)
    outlook = brief.hiring_outlook
    print(
        "Brief",
        brief.run_notes.summary_source,
        "insights",
        len(brief.insights),
        "linked",
        sum(s.url is not None for s in brief.sources),
        "pay band",
        brief.recommendations.salary_band is not None,
        "summary findings",
        len(brief.summary_metric_ids),
    )
    print(
        "Outlook",
        outlook.label,
        outlook.confidence,
        "eligible",
        len(outlook.eligible_ids),
        "active employers",
        outlook.active_employers,
        "assumption",
        outlook.assumption,
    )
    return (
        analysis_ok
        and state["status"] == "brief_ready"
        and restored == brief
        and markdown(restored) == text
        and text.count("**Hiring outlook — ") == 1
        and {s.source_id for s in brief.sources} == set(state["postings"])
        and all(s.url for s in brief.sources)
    )


if __name__ == "__main__":
    sys.exit(run_check(RunPolicy(target=1, brief=True), verify))
