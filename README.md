# Talent Market Scout

Talent Market Scout will help a hiring manager compare job demand, advertised pay, requested skills and hiring difficulty using traceable job postings.

**Sprint 3 is ready for review.** The CLI can now collect job ads through a Gemini-bound LangChain tool and Adzuna. LangGraph enforces the search plan, approval step, retry limits and stopping conditions. Each accepted ad links back to the search that found it.

**Live check passed on 12 December 2026.** [GitHub Actions](https://github.com/harshit234/talent-market-scout/actions/runs/48996578848) verified Gemini tool selection and Adzuna retrieval. One search for Data Analyst in Bangalore returned 50 rows and retained 50 unique listings. The default CLI still runs offline. All 172 automated tests use local responses. Market calculations and the brief come in later sprints.

[Review Sprint 3](docs/sprints/03/README.md) · [Inspect the simulated retrieval trace](docs/sprints/03/trace.json) · [Sprint 2](docs/sprints/02/README.md) · [Sprint 1](docs/sprints/01/README.md) · [Architecture](docs/sprints/00/Talent_Market_Scout_Sprint_0.pdf)

## Run the offline demo

Use Python 3.12. Clone the repository and enter the project folder. For an existing checkout, run `git pull --ff-only` and reinstall the updated dependencies.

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

### Pause and resume an offline request

1. For the role, enter `Software Engineer`. For location, enter `Austin, Texas`.
2. Check that the proposed plan shows **zero searches**. Type `:pause` at the approval prompt. The CLI prints the resume command.
3. Reopen the terminal in the same folder and use the same Python environment. Run the printed command, replacing `python` with `.\.venv\Scripts\python.exe` on Windows if needed.
4. Choose `edit`, enter `35` for the target and `14` for the lookback. Editing approves that plan. Verify that the 60-day fallback disappeared. The demo source returns 50 fixture IDs because the target is a stopping threshold.

Use `python -m scout --show THREAD_ID --json` to inspect the saved questions, answers, plan and search history. Each request gets a fresh thread ID. The optional `--review` flag defaults to off. Without it, a clear request such as `python -m scout --request "Data Analyst, Bangalore"` goes straight through.

The local database defaults to `.scout/checkpoints.sqlite`. It contains the text you enter and any retrieved listings. Use example data and keep the database private. The [review guide](docs/sprints/02/README.md) explains the JSON interface, concurrency limits and restart tests.

## Opt in to live retrieval

Use the [setup and review guide](docs/sprints/03/README.md#run-a-live-check-on-your-machine) to configure the three credentials in a private local `.env`. The [template](.env.example) contains empty credential fields. The first command checks presence only. The second creates a plan and waits for your decision before contacting Gemini and Adzuna.

```shell
python -m scout --check-config
python -m scout --live --country in --request "Data Analyst, Bangalore" --review
```

Use `in` for India, `us` for the United States or `gb` for the United Kingdom. Keep the original `--live --country` flags when resuming. To inspect a completed run without credentials, use `python -m scout --show THREAD_ID --json`. The `searches[].added_ids` values link to `listings[].source_id`. A partial sample or failed call is labelled explicitly.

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
    J --> U{Valid call?}
    U -->|Yes| K[Fetch and deduplicate]
    U -->|Failure with earlier ads| O
    U -->|Failure without ads| Q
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

The parser expects `role, location` and recognises a small set of ambiguous phrases. The single-machine CLI serialises writes to one SQLite database. Anyone with access to the database can read its threads. The small title and location dictionaries can miss valid matches. Live verification covers one role and city. The CLI currently stops at the evidence handoff.

## Delivery plan

| Sprint | Review milestone | Status |
| --- | --- | --- |
| 0 | Architecture, state schema and routing decisions | Approved |
| 1 | Compiled StateGraph, typed state and offline routing tests | Approved |
| 2 | Clarification, checkpointed resume and optional plan review | Approved |
| 3 | Model-bound jobs tool, relevance filtering, deduplication and bounded retries | In review |
| 4 | Batch analysis, pay normalization, skill counts and demand metrics | Planned |
| 5 | Validated brief, evidence links, confidence labels and outlook | Planned |
| 6 | Web interface, human input and report downloads | Planned |
| 7 | Failure recovery, large samples and evidence checks | Planned |
| 8 | Setup guide, two sample runs, write-up and demo | Planned |

Each sprint ends with a review of changes, verification results, limitations and the next milestone.
