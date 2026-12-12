"""Run deterministic offline scenarios and show the nodes LangGraph actually visited."""

import argparse
from dataclasses import dataclass

from .graph import build_graph
from .offline import OfflineSteps, sample
from .state import Attempt, PlanReview, Record, ReplySet, RunPolicy, Status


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
    )


def main() -> None:
    scenarios = demos()
    parser = argparse.ArgumentParser(
        description="Trace an offline Talent Market Scout scenario."
    )
    parser.add_argument("--demo", choices=scenarios, default="clear")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable trace.")
    args = parser.parse_args()
    report = run_demo(scenarios[args.demo])
    if args.json:
        print(report.model_dump_json(indent=2, exclude_none=True))
        return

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
    for note in report.notes:
        print(f"Note       {note}")


if __name__ == "__main__":
    main()
