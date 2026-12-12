"""Terminal and JSON interfaces over the same checkpointed session operations."""

import argparse
import json
import sqlite3
from pathlib import Path

from filelock import Timeout

from .offline import OfflineSteps, sample
from .sessions import SessionError, Sessions, Turn
from .state import RunPolicy

DEFAULT_DB = Path(".scout/checkpoints.sqlite")


def display(turn: Turn) -> None:
    print(f"Thread     {turn.thread_id}")
    print(f"Request    {turn.raw_request}")
    print(f"Status     {turn.status}")
    if turn.plan:
        print(f"Target     {turn.plan.target} unique postings")
        for query in turn.plan.queries:
            print(f"Query      {query.title} | {query.location} | {query.days} days")
    print(
        f"Searches   {len(turn.searches)} simulated | {turn.unique_records} unique fixture IDs"
    )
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


def converse(sessions: Sessions, turn: Turn, database: Path) -> None:
    print("OFFLINE SEARCH | Real human input, synthetic job IDs. No network calls.")
    display(turn)
    while turn.interrupt_id:
        print("Type :pause to leave this prompt for later.")
        try:
            reply = collect(turn)
        except (KeyboardInterrupt, EOFError):
            print(
                f"Pending prompt saved. Unsubmitted text is discarded.\n"
                f'python -m scout --resume {turn.thread_id} --db "{database}"'
            )
            return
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


def session_command(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.review and args.request is None:
        parser.error("--review is set only when starting a request")
    supplied = args.reply is not None or args.interrupt_id is not None
    if supplied and not (args.resume and args.reply and args.interrupt_id):
        parser.error("a scripted reply requires --resume, --interrupt-id and --reply")
    if args.resume is not None and args.json and not supplied:
        parser.error("use --show to read a prompt or supply --interrupt-id and --reply")

    database = args.db or DEFAULT_DB
    steps = OfflineSteps(
        results=(sample(*range(1, 51)), sample(50, 51, 52)), extend_window=True
    )
    sessions = Sessions(database, steps)
    try:
        if args.request is not None:
            turn = sessions.start(args.request, policy=RunPolicy(review_required=args.review))
        elif supplied:
            payload = json.loads(args.reply)
            if not isinstance(payload, dict):
                parser.error("--reply must be a JSON object")
            turn = sessions.resume(args.resume, args.interrupt_id, payload)
        else:
            turn = sessions.read(args.show if args.show is not None else args.resume)

        if args.json:
            print(
                json.dumps(
                    {"mode": "offline_fixture", **turn.model_dump(mode="json")}, indent=2
                )
            )
        elif args.show is not None or supplied:
            display(turn)
            for q in turn.questions:
                print(f"Question   {q.prompt}")
        else:
            converse(sessions, turn, database)
    except (ValueError, OSError, sqlite3.Error, Timeout) as exc:
        parser.error(str(exc))
