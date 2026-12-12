# Talent Market Scout

Talent Market Scout will help a hiring manager compare job demand, advertised pay, requested skills and hiring difficulty using traceable job postings.

**Sprint 2 is ready for review.** Start a hiring request, answer clarifying questions, close the terminal and resume later. You can also approve, edit or cancel the search plan before any search runs.

The pauses and SQLite checkpoints are real. All search results use synthetic IDs. No provider credentials are needed and no market estimates are produced.

[Review Sprint 2](docs/sprints/02/README.md) · [Follow a saved conversation](docs/sprints/02/trace.json) · [Sprint 1 tests and design](docs/sprints/01/README.md) · [Architecture](docs/sprints/00/Talent_Market_Scout_Sprint_0.pdf)

## Run the offline demo

Use Python 3.12. Clone the repository and enter the project folder. If you already have Sprint 1, pull the latest changes and reinstall the updated dependencies.

```shell
git clone https://github.com/harshit234/talent-market-scout.git
cd talent-market-scout
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scout --request "Engineer, Texas" --review
.\.venv\Scripts\python.exe -m pytest -q
```

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m scout --request "Engineer, Texas" --review
python -m pytest -q
```

### Try a real pause

1. For the role, enter `Software Engineer`. For location, enter `Austin, Texas`.
2. Check that the proposed plan shows **zero searches**. Type `:pause` at the approval prompt. The CLI prints the resume command.
3. Reopen the terminal in the same folder and use the same Python environment. Run the printed command, replacing `python` with `.\.venv\Scripts\python.exe` on Windows if needed.
4. Choose `edit`, enter `35` for the target and `14` for the lookback. Editing approves that plan. Verify that the 60-day fallback disappeared. The demo source returns 50 fixture IDs because the target is a stopping threshold.

Use `python -m scout --show THREAD_ID --json` to inspect the saved questions, answers, plan and search history. Each request gets a fresh thread ID. The optional `--review` flag defaults to off. Without it, a clear request such as `python -m scout --request "Data Analyst, Bangalore"` goes straight through.

The local database defaults to `.scout/checkpoints.sqlite`. It contains the text you enter. Use example data and keep the database private. The [review guide](docs/sprints/02/README.md) explains the JSON interface, concurrency limits and restart tests.

## Reproduce the scripted scenarios

The original [nine traces](docs/sprints/01/traces.json) remain available as repeatable offline demos. The demos do not open a database. Use the same environment’s Python executable and add `--json` for machine-readable output.

| Command | What to look for |
| --- | --- |
| `python -m scout --demo sparse` | Three searches return nine records with seven unique IDs. |
| `python -m scout --demo clear` | A fully specified request skips clarification. |
| `python -m scout --demo ambiguous` | “Engineer, Texas” produces two questions and stops before fetching. |
| `python -m scout --demo clarified` | A scripted reply resolves the scope to Software Engineer in Austin. |
| `python -m scout --demo vague` | Two vague replies exhaust the clarification budget. |
| `python -m scout --demo cancelled` | The simulated reviewer cancels before a search starts. |
| `python -m scout --demo empty` | A successful query returns zero matches. |
| `python -m scout --demo failed` | A simulated timeout produces a separate failure status. |
| `python -m scout --demo partial --json` | A later failure preserves two previously collected IDs. |

## How the graph makes decisions

The workflow uses a typed state and explicit conditional edges. The `ask` node pauses for the user. Each accepted reply goes back through scope validation, up to two replies. Only `broaden` can increment the search round. A run can issue at most three searches.

```mermaid
flowchart TD
    A[Read request] --> B{Scope clear?}
    B -->|Missing details| C{Replies left?}
    C -->|No| D[Needs input]
    C -->|Yes| E[Ask]
    E -->|Resume with answers| B
    E -->|Unanswered| F[Wait on same thread]
    F -->|Reply| E
    B -->|Clear| G[Build plan]
    G --> H{Plan review}
    H -->|Cancelled| I[Cancelled]
    H -->|Wait for valid reply| R[Plan review pause]
    R -->|Resume| H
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

The parser expects `role, location` and recognises a small set of ambiguous phrases. The single-machine CLI serialises writes to one SQLite database. Anyone with access to the database can read its threads. Live listings, model-driven tool selection, analysis and brief generation are future stages.

## Delivery plan

| Sprint | Review milestone | Status |
| --- | --- | --- |
| 0 | Architecture, state schema and routing decisions | Approved |
| 1 | Compiled StateGraph, typed state and offline routing tests | Approved |
| 2 | Clarification, checkpointed resume and optional plan review | In review |
| 3 | Model-bound jobs tool, relevance filtering, deduplication and bounded retries | Planned |
| 4 | Batch analysis, pay normalization, skill counts and demand metrics | Planned |
| 5 | Validated brief, evidence links, confidence labels and outlook | Planned |
| 6 | Web interface, human input and report downloads | Planned |
| 7 | Failure recovery, large samples and evidence checks | Planned |
| 8 | Setup guide, two sample runs, write-up and demo | Planned |

Each sprint ends with a review of changes, verification results, limitations and the next milestone.
