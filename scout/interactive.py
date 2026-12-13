"""Terminal and JSON interfaces over the same checkpointed session operations."""

import argparse
import json
import sqlite3
from contextlib import ExitStack
from pathlib import Path

from filelock import Timeout

from .graph import Steps
from .offline import OfflineSteps, sample
from .render import export, markdown
from .sessions import SessionError, Sessions, Turn
from .state import Frequency, MarketMetrics, RunPolicy

DEFAULT_DB = Path(".scout/checkpoints.sqlite")


def display_metrics(metrics: MarketMetrics) -> None:
    def ranking(items: list[Frequency]) -> str:
        return ", ".join(f"{item.name} ({item.count})" for item in items[:5]) or "Unavailable"

    demand, pay, skills = metrics.demand, metrics.pay, metrics.skills
    recent = (
        "Unavailable"
        if demand.recent_pct is None
        else (
            f"{len(demand.recent_ids)}/{len(demand.dated_ids)} dated ({demand.recent_pct:g}%)"
        )
    )
    print(f"Last 7d    {recent}")
    print(f"Employers  {ranking(demand.employers)}")
    print(
        f"Pay        {len(pay.disclosed_ids)}/{demand.count} disclosed "
        f"({pay.disclosure_pct:g}%), {len(pay.comparable_ids)} comparable"
    )
    if pay.median is not None and pay.p25 is not None and pay.p75 is not None:
        print(
            f"Annual     {pay.currency} median {pay.median:,.2f} | "
            f"middle 50% {pay.p25:,.2f} to {pay.p75:,.2f}"
        )
    print(f"Skills     {ranking(skills.ranking)}")
    print(f"Coverage   {len(skills.reviewed_ids)}/{demand.count} ads reviewed for skills")


def display(turn: Turn) -> None:
    print(f"Thread     {turn.thread_id}")
    if turn.brief:
        print(markdown(turn.brief), end="")
        return
    print(f"Request    {turn.raw_request}")
    print(f"Status     {turn.status}")
    if turn.plan:
        print(f"Target     {turn.plan.target} unique postings")
        if turn.request.currency:
            print(f"Pay        Compare {turn.request.currency} only, without conversion")
        for query in turn.plan.queries:
            print(f"Query      {query.title} | {query.location} | {query.days} days")
    if turn.country:
        print(f"Source     Adzuna ({turn.country.upper()}) | {turn.unique_records} listings")
        for search in turn.searches:
            stats = search.stats
            if stats:
                print(
                    f"Search     {search.query.title} | {search.query.days} days"
                    f" | {search.query.order}"
                    f" | {stats.pages} pages | {stats.raw} received | {stats.invalid} invalid"
                    f" | {stats.excluded} out of scope | {stats.duplicates} duplicates"
                    f" | {search.added} new | {stats.stop}"
                )
        for ad in (turn.listings or [])[:3]:
            print(
                f"Listing    {ad.title} | {ad.employer or 'Unknown employer'}"
                f" | {ad.url or ad.source_id}"
            )
        if turn.listings:
            print("Use --show with this thread ID and --json to inspect all listings.")
    else:
        print(
            f"Searches   {len(turn.searches)} simulated | "
            f"{turn.unique_records} unique fixture IDs"
        )
    if turn.metrics:
        display_metrics(turn.metrics)
    elif turn.analysis_requested and turn.interrupt_id:
        print("Analysis   Gemini will receive listing titles and description excerpts.")
        if turn.brief_requested:
            print("Brief      Gemini can select verified highlights for the summary.")
    for note in turn.notes:
        print(f"Note       {note}")


def ask(prompt: str) -> str:
    value = input(prompt + "  ").strip()
    if value == ":pause":
        raise EOFError
    return value


def collect(turn: Turn) -> dict[str, object]:
    if turn.status == "clarification_required":
        return {q.field: text for q in turn.questions if (text := ask(q.prompt))}
    action = ask("Approve, edit or cancel?").casefold()
    reply: dict[str, object] = {"action": action}
    if action == "edit":
        print("Editing approves the revised plan. Leave one field blank to keep it.")
        target = ask("New target (positive integer)?")
        days = ask("Lookback in days (1–60, applies to all queries)?")
        if target:
            reply["target"] = int(target)
        if days:
            reply["days"] = int(days)
    return reply


def converse(sessions: Sessions, turn: Turn, database: Path) -> Turn:
    flags = f" --live --country {turn.country}" if turn.country else ""
    if turn.country:
        print("LIVE SEARCH | Gemini selects queries. Adzuna supplies listings.")
    else:
        print("OFFLINE SEARCH | Real human input, synthetic job IDs. No network calls.")
    display(turn)
    while turn.interrupt_id:
        print("Type :pause to leave this prompt for later.")
        try:
            reply = collect(turn)
        except (KeyboardInterrupt, EOFError):
            print(
                f"Pending prompt saved. Unsubmitted text is discarded.\n"
                f'python -m scout --resume {turn.thread_id}{flags} --db "{database}"'
            )
            return turn
        except ValueError:
            print("Use whole numbers for the target and lookback.")
            continue
        try:
            turn = sessions.resume(turn.thread_id, turn.interrupt_id, reply)
        except SessionError:
            raise
        except ValueError as exc:
            print(f"Invalid reply. {exc}")
            continue
        display(turn)
    return turn


def session_command(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.review and args.request is None:
        parser.error("--review is set only when starting a request")
    supplied = args.reply is not None or args.interrupt_id is not None
    if supplied and not (args.resume and args.reply and args.interrupt_id):
        parser.error("a scripted reply requires --resume, --interrupt-id and --reply")
    if args.resume is not None and args.json and not supplied:
        parser.error("use --show to read a prompt or supply --interrupt-id and --reply")

    database = args.db or DEFAULT_DB
    try:
        with ExitStack() as stack:
            steps: Steps
            if args.live:
                from .live import live_steps

                steps = stack.enter_context(live_steps(args.country))
            else:
                steps = OfflineSteps(
                    results=(sample(*range(1, 51)), sample(50, 51, 52)), extend_window=True
                )
            sessions = Sessions(database, steps)
            if args.request is not None:
                turn = sessions.start(
                    args.request,
                    policy=RunPolicy(
                        review_required=args.review,
                        analyse=args.analyse,
                        brief=args.brief,
                        seniority=args.seniority,
                        work_mode=args.work_mode,
                        currency=args.currency,
                    ),
                )
            elif supplied:
                payload = json.loads(args.reply)
                if not isinstance(payload, dict):
                    parser.error("--reply must be a JSON object")
                turn = sessions.resume(args.resume, args.interrupt_id, payload)
            else:
                turn = sessions.read(args.show if args.show is not None else args.resume)

            if args.resume is not None and turn.country != steps.market():
                raise SessionError("Use the original retrieval mode and country to resume.")
            if args.json:
                mode = "live_adzuna" if turn.country else "offline_fixture"
                print(json.dumps({"mode": mode, **turn.model_dump(mode="json")}, indent=2))
            elif args.show is not None or supplied:
                display(turn)
                for q in turn.questions:
                    print(f"Question   {q.prompt}")
            else:
                turn = converse(sessions, turn, database)
            if args.export and turn.brief:
                export(turn.brief, args.export)
            elif args.export and not turn.interrupt_id:
                parser.error("No verified brief for this thread. No files written.")
    except (ValueError, OSError, sqlite3.Error, Timeout) as exc:
        parser.error(str(exc))
