# Talent Market Scout

Talent Market Scout will help a hiring manager compare job demand, advertised pay, requested skills and hiring difficulty using traceable job postings.

**Sprint 1 is ready for review.** The Python app runs a real LangGraph state machine with scripted replies and synthetic posting IDs. It makes no jobs API or model calls and produces no market estimates. No credentials are needed.

[Review Sprint 1](docs/sprints/01/README.md) · [Inspect nine execution traces](docs/sprints/01/traces.json) · [See the architecture](docs/sprints/00/Talent_Market_Scout_Sprint_0.pdf)

## Run the offline demo

Use Python 3.12. Clone the repository and enter the project folder.

```shell
git clone https://github.com/harshit234/talent-market-scout.git
cd talent-market-scout
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scout --demo sparse
.\.venv\Scripts\python.exe -m pytest -q
```

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m scout --demo sparse
python -m pytest -q
```

The sparse demo receives nine records over three searches. Two IDs repeat, leaving seven distinct IDs. The graph reaches its search limit and returns `partial_evidence`. The trace shows each node that ran.

## Try other routes

Use the same environment’s Python executable in the examples below. Add `--json` for machine-readable output.

| Command | What to look for |
| --- | --- |
| `python -m scout --demo clear` | A fully specified request skips clarification. |
| `python -m scout --demo ambiguous` | “Engineer, Texas” produces two questions and stops before fetching. |
| `python -m scout --demo clarified` | A scripted reply resolves the scope to Software Engineer in Austin. |
| `python -m scout --demo vague` | Two vague replies exhaust the clarification budget. |
| `python -m scout --demo cancelled` | The simulated reviewer cancels before a search starts. |
| `python -m scout --demo empty` | A successful query returns zero matches. |
| `python -m scout --demo failed` | A simulated timeout produces a separate failure status. |
| `python -m scout --demo partial --json` | A later failure preserves two previously collected IDs. |

## How the graph makes decisions

The workflow uses a typed state and explicit conditional edges. Each visit to `ask` consumes a scripted reply or ends the run. Only `broaden` can increment the search round. A run can issue at most three searches.

```mermaid
flowchart TD
    A[Read request] --> B{Scope clear?}
    B -->|Missing details| C{Replies left?}
    C -->|No| D[Needs input]
    C -->|Yes| E[Ask]
    E -->|Scripted reply| B
    E -->|No reply| F[Clarification required]
    B -->|Clear| G[Build plan]
    G --> H{Plan review}
    H -->|Cancelled| I[Cancelled]
    H -->|Invalid or missing| D
    H -->|Allowed| J[Choose unused query]
    J --> K[Fetch and merge IDs]
    K --> L{Evaluate evidence}
    L -->|Thin sample and expansion allowed| M[Broaden]
    M --> J
    L -->|Target met| N[Ready for analysis]
    L -->|Usable but incomplete| O[Partial evidence]
    L -->|Success without matches| P[No results]
    L -->|Failure without evidence| Q[Source failed]
```

The [47 original cases](docs/sprints/00/Sprint_0_Routing_Cases.csv) drive [tests of the actual transitions](tests/test_routing_cases.py). The [workflow tests](tests/test_workflow.py) also check independent runs, partial failures, duplicate records, invalid input and a 201-record handoff.

## Current limits

The fixture parser handles a narrow set of role and location examples. Scripted answers exercise the routes within one run. There is no saved conversation to resume yet. Searches return predefined IDs, so only exact ID deduplication is exercised. Analysis and brief generation are future stages.

## Delivery plan

| Sprint | Review milestone | Status |
| --- | --- | --- |
| 0 | Architecture, state schema and routing decisions | Approved |
| 1 | Compiled StateGraph, typed state and offline routing tests | In review |
| 2 | Clarification, checkpointed resume and optional plan review | Planned |
| 3 | Model-bound jobs tool, relevance filtering, deduplication and bounded retries | Planned |
| 4 | Batch analysis, pay normalization, skill counts and demand metrics | Planned |
| 5 | Validated brief, evidence links, confidence labels and outlook | Planned |
| 6 | Web interface, human input and report downloads | Planned |
| 7 | Failure recovery, large samples and evidence checks | Planned |
| 8 | Setup guide, two sample runs, write-up and demo | Planned |

Each sprint ends with a review of changes, verification results, limitations and the next milestone.
