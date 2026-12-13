"""Run scripted scenarios or checkpointed offline and live sessions."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from .graph import build_graph
from .interactive import display_metrics, session_command
from .offline import OfflineSteps, analysis_fixture, sample
from .render import export, markdown
from .report import MarketBrief
from .state import (
    Attempt,
    BatchResult,
    MarketMetrics,
    PlanReview,
    Posting,
    Record,
    ReplySet,
    RunPolicy,
    Status,
)


@dataclass(frozen=True)
class Demo:
    request: str
    steps: OfflineSteps
    policy: RunPolicy = RunPolicy()


CLEAR = "Data Analyst, Bangalore"
AMBIGUOUS = "Engineer, Texas"


def demos() -> dict[str, Demo]:
    enough = sample(*range(1, 51))
    return {
        "clear": Demo(CLEAR, OfflineSteps(results=(enough,))),
        "ambiguous": Demo(AMBIGUOUS, OfflineSteps()),
        "clarified": Demo(
            AMBIGUOUS,
            OfflineSteps(
                replies=(ReplySet(role="Software Engineer", location="Austin, Texas"),),
                results=(enough,),
            ),
        ),
        "vague": Demo(AMBIGUOUS, OfflineSteps(replies=(ReplySet(), ReplySet()))),
        "sparse": Demo(
            CLEAR,
            OfflineSteps(
                variants=("Analytics Specialist",),
                extend_window=True,
                results=(sample(1, 2, 3, 4), sample(4, 5, 6), sample(6, 7)),
            ),
        ),
        "empty": Demo(CLEAR, OfflineSteps(results=(sample(),))),
        "failed": Demo(CLEAR, OfflineSteps(results=(sample(error="Simulated timeout"),))),
        "partial": Demo(
            CLEAR,
            OfflineSteps(
                variants=("Analytics Specialist",),
                results=(sample(1, 2), sample(error="Simulated rate limit")),
            ),
        ),
        "cancelled": Demo(
            CLEAR,
            OfflineSteps(decision=PlanReview(action="cancel")),
            RunPolicy(review_required=True),
        ),
    }


class DemoReport(Record):
    mode: str = "offline_fixture"
    request: str
    trace: list[str]
    status: Status
    questions: list[str]
    scripted_replies: list[ReplySet]
    searches: list[Attempt]
    unique_fixture_ids: int
    notes: list[str]
    metrics: MarketMetrics | None = None
    batches: dict[str, BatchResult] | None = None
    listings: list[Posting] | None = None
    brief: MarketBrief | None = None


def run_demo(demo: Demo) -> DemoReport:
    graph = build_graph(demo.steps, demo.policy)
    trace: list[str] = []
    state = None
    for event in graph.stream(
        {"raw_request": demo.request}, stream_mode=["updates", "values"], version="v2"
    ):
        if event["type"] == "updates":
            trace.extend(event["data"].keys())
        elif event["type"] == "values":
            state = event["data"]

    if state is None:
        raise RuntimeError("Graph produced no state")
    return DemoReport(
        request=demo.request,
        trace=trace,
        status=state["status"],
        questions=[q.prompt for q in state["questions"]],
        scripted_replies=state["answers"],
        searches=state["attempts"],
        unique_fixture_ids=len(state["postings"]),
        notes=state["notes"],
        brief=state["brief"],
        metrics=state["metrics"],
        batches=state["batches"] if state["metrics"] else None,
        listings=list(state["postings"].values()) if state["metrics"] else None,
    )


def main() -> None:
    scenarios = demos()
    scenarios["analysis"] = Demo(
        "Data Analyst, Austin, Texas",
        OfflineSteps(results=(analysis_fixture(),)),
        RunPolicy(analyse=True, target=10),
    )
    scenarios["brief"] = Demo(
        "Data Analyst, Austin, Texas",
        OfflineSteps(results=(analysis_fixture(),)),
        RunPolicy(brief=True, target=10),
    )
    scenarios["brief-clarified"] = Demo(
        AMBIGUOUS,
        OfflineSteps(
            results=(analysis_fixture("Data Engineer"),),
            replies=(ReplySet(role="Data Engineer", location="Austin, Texas"),),
        ),
        RunPolicy(brief=True, target=10),
    )
    parser = argparse.ArgumentParser(
        prog="talent-scout",
        description="Offline by default. Opt in to Gemini and Adzuna with --live.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", choices=scenarios, help="Run a scripted demo (default: clear).")
    mode.add_argument(
        "--request", metavar="TEXT", help='Start a request such as "Engineer, Texas".'
    )
    mode.add_argument("--resume", metavar="THREAD", help="Continue a saved conversation.")
    mode.add_argument("--show", metavar="THREAD", help="Read a thread without resuming.")
    mode.add_argument(
        "--check-config", action="store_true", help="Check local settings without connecting."
    )
    parser.add_argument(
        "--live", action="store_true", help="Use Gemini and Adzuna for a request or resume."
    )
    parser.add_argument(
        "--country", choices=("in", "us", "gb"), help="Adzuna country for --live."
    )
    parser.add_argument("--seniority", choices=("Junior", "Senior", "Lead", "Principal"))
    parser.add_argument("--work-mode", choices=("Remote", "Hybrid", "On-site"))
    parser.add_argument("--currency", choices=("GBP", "USD", "INR"))
    parser.add_argument(
        "--review", action="store_true", help="Require plan approval before search."
    )
    parser.add_argument(
        "--db", type=Path, help="SQLite file (default .scout/checkpoints.sqlite)."
    )
    parser.add_argument("--interrupt-id", help="Pending ID for a noninteractive reply.")
    parser.add_argument("--reply", help="JSON object for the pending prompt.")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable trace.")
    parser.add_argument(
        "--analyse",
        "--analyze",
        action="store_true",
        help="Analyse a new live sample, sending titles and snippets to Gemini.",
    )
    parser.add_argument(
        "--brief",
        action="store_true",
        help="Analyse a new live sample and build a verified brief. Includes --analyse.",
    )
    parser.add_argument(
        "--export",
        type=Path,
        metavar="DIR",
        help="Write brief.md and brief.json for a completed brief.",
    )
    args = parser.parse_args()
    if (args.seniority or args.work_mode or args.currency) and not (args.live and args.request):
        parser.error("preferences require a new --live --request")
    if args.brief and (not args.live or args.request is None):
        parser.error("--brief requires a new --live --request. Use --demo brief offline.")
    if args.export and not (
        args.brief
        or args.demo in ("brief", "brief-clarified")
        or args.show is not None
        or args.resume is not None
    ):
        parser.error("--export needs a brief, a saved thread or a brief demo")
    if args.analyse and (not args.live or args.request is None):
        parser.error("--analyse requires a new --live --request. Use --demo analysis offline.")
    if args.live != (args.country is not None):
        parser.error("use --live and --country together")
    if args.live and args.request is None and args.resume is None:
        parser.error("--live requires --request or --resume")
    if any(value is not None for value in (args.request, args.resume, args.show)):
        session_command(parser, args)
        return
    if args.review or any(
        value is not None for value in (args.db, args.reply, args.interrupt_id)
    ):
        parser.error("session options require --request, --resume or --show")
    if args.check_config:
        from .live import settings

        try:
            settings()
        except ValueError as exc:
            parser.error(str(exc))
        print(
            '{"configured": true, "connected": false}'
            if args.json
            else "Required settings are present. No connection or credential test performed."
        )
        return
    report = run_demo(scenarios[args.demo or "clear"])
    if report.brief and args.export:
        try:
            export(report.brief, args.export)
        except OSError as exc:
            parser.error(str(exc))
    if args.json:
        print(report.model_dump_json(indent=2, exclude_none=report.brief is None))
        return

    if report.brief:
        print(markdown(report.brief), end="")
        return
    if report.metrics:
        print("OFFLINE ANALYSIS | Synthetic listings. No network calls.")
    else:
        print("OFFLINE DEMO | Synthetic IDs only. No live job search or market brief.")
    print(f"Request    {report.request}")
    print("Nodes      " + " -> ".join(report.trace))
    for question in report.questions:
        print(f"Question   {question}")
    for reply in report.scripted_replies:
        print(f"Scripted   {reply.model_dump(exclude_none=True) or '(no details)'}")
    for index, attempt in enumerate(report.searches, 1):
        query = attempt.query
        print(
            f"Search {index}   {query.title} | {query.location} | {query.days} days | "
            f"{attempt.received} received | {attempt.added} new"
        )
    print(f"Result     {report.status} | {report.unique_fixture_ids} unique fixture IDs")
    if report.metrics:
        display_metrics(report.metrics)
    for note in report.notes:
        print(f"Note       {note}")


if __name__ == "__main__":
    main()
