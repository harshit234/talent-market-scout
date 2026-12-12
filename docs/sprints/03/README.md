# Sprint 3 review · Search and evidence collection

**Live integration verified on 12 December 2026.** A clean Python 3.12 environment passed 172 offline tests. A separate [GitHub Actions run](https://github.com/harshit234/talent-market-scout/actions/runs/48996578848) used all three repository secrets. Gemini returned a valid tool call for Data Analyst in Bangalore, India. Adzuna returned 50 rows in one search. All 50 passed the automated filters and deduplication. LangGraph reached `ready_for_analysis`.

The [live check](../../../.github/workflows/sprint3-live.yml) uses a one-listing threshold and one page per query. It keeps the entire qualifying page. These counts describe a single sample. No individual listing was manually audited. The workflow publishes only status and counts and retains no listing dataset. It runs on changes to its workflow file on main or via **Actions → Sprint 3 live check → Run workflow** on main. Reruns use provider quota.

[Project setup](../../../README.md) · [Simulated search trace](trace.json) · [Previous review](../02/README.md)

## What changed for the hiring manager

Start with a role, location and explicit market. For `Data Analyst, Bangalore` in India, the initial plan targets 50 unique listings from the past 30 days. It also offers a related title, `analytics specialist`, and a 60-day search for the original title. Use `--review` to see all options before a search. Editing the date window applies it to every title and removes repeated options. Cancelling ends the run without calling either service.

When a search finishes, the terminal shows the counts and up to three example listings. The JSON view retains the full accepted sample, query history, source identifiers and exclusions. A small sample stays labelled as partial evidence. No salary summary or hiring recommendation is produced at this stage.

## Inspect the offline example

The [recorded example](trace.json) uses synthetic rows and a fixed clock. The test reloads it from SQLite and compares the result to the published file after replacing the random thread ID. The example uses the same graph, bound tool, HTTP response parser, filters and checkpoint logic as a live search.

| Query in Bangalore | Rows | Invalid | Out of scope | Duplicate | New | New listing ID |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Data Analyst, 30 days | 4 | 1 | 1 | 1 | 1 | `adzuna:101` |
| Analytics Specialist, 30 days | 1 | 0 | 0 | 0 | 1 | `adzuna:103` |
| Data Analyst, 60 days | 2 | 0 | 0 | 1 | 1 | `adzuna:104` |
| **Total** | **7** | **1** | **1** | **2** | **3** | |

One record lacked required fields and one was for a Data Architect. The first listing appeared three times. Only its first occurrence counted. The final posting was old enough to require the 60-day window. The graph stopped at `partial_evidence` after two expansions because 3 was below the target of 50. These numbers illustrate the workflow and carry no market meaning.

To verify a record, find its ID in `searches[].added_ids`, open the corresponding `listings[].source_id` and inspect the original job URL when available. Each attempt includes the query, a fingerprint, UTC retrieval time, page and HTTP request counts, result counts, stop reason and any redacted error. Within each successful page, rows received equal invalid rows plus exclusions plus duplicates plus new postings.

## Who controls the search

| Component | Decision or responsibility |
| --- | --- |
| [Planner](../../../scout/planning.py) | Parse `role, location`, preserve clarifications and offer a small list of related titles and allowed windows. |
| [LangGraph](../../../scout/graph.py) and [routing rules](../../../scout/routing.py) | Pause for unclear scope or review, enforce the original first query, then allow only unused options. Branch on validated evidence and error state. |
| [Gemini and LangChain](../../../scout/live.py) | Gemini selects a permitted option and sort order through one bound `search_jobs` call. The prompt contains the market, remaining options and previous queries with new counts. It excludes descriptions, credentials and the HTTP budget. |
| [Adzuna client](../../../scout/adzuna.py) | Supply authentication locally. Request each page within limits. Separate a successful empty page from an invalid payload or an access failure. |
| [Evidence parser](../../../scout/listings.py) | Check title, location and UTC posting date, clean display text, preserve salary flags and deduplicate across pages and rounds. |
| [Checkpoint sessions](../../../scout/sessions.py) | Save the results, reject a change of provider mode or country on resume and allow offline inspection of a saved run. |

Only the graph selects the next node. The same validated state leads to the same route. A live provider can return different results or choose a different permitted expansion.

```mermaid
flowchart TD
    A[Plan allowed] --> B[Select unused query]
    B --> C{One valid tool call?}
    C -->|First invalid reply| D[Request one correction]
    D --> C
    C -->|Valid| E[Fetch and filter pages]
    E --> F{Search outcome}
    F -->|Target reached| G[Ready for analysis]
    F -->|Thin and expansion allowed| H[Broaden once]
    H --> B
    C -->|Rejected again or provider error| I{Any saved listings?}
    F -->|Source error| I
    I -->|Yes| J[Partial evidence]
    I -->|No| K[Source failed]
    F -->|Below target and no options left| L{Any matches?}
    L -->|Yes| J
    L -->|No| M[No results]
```

## Limits and failure handling

- **Model output.** Only `title`, `location`, `days` and `order` are accepted. Wrong tools, several calls, unexpected arguments, repeated searches and changes to the allowed scope are rejected. Gemini gets one chance to repair malformed output. The graph also checks the selected plan independently. A provider exception stops selection.
- **Search budget.** One original query and at most two expansions. Each search requests up to five pages of 50 rows. The target is a stopping threshold. All qualifying ads on the final page are kept. Sorting differently never creates a fresh query.
- **HTTP budget.** Each page has a 10-second HTTPX timeout and at most one retry for a transient network error or HTTP 408, 429, 500, 502, 503 or 504. A short numeric `Retry-After` is respected. Longer or unrecognised waits end the attempt. Access failures and malformed responses stop the search. The maximum is 30 Adzuna HTTP attempts across a full run, including retries.
- **Evidence quality.** The title and location must contain the query tokens after normalisation. For example, Bengaluru matches Bangalore and TX matches Texas. The timestamp must be timezone-aware and inside the selected window. Duplicate checks use a provider ID and a canonicalised URL. When both are absent, the fallback is employer, title, location and posting day. Distinct same-day openings can collide under this fallback. A posting without a usable link cannot be opened from the report.
- **Pay.** Positive bounds and the provider's predicted-pay flag are stored independently. Missing prediction status stays unknown. Invalid or reversed amounts are discarded. The example includes one reported minimum and one predicted maximum. Calculation of comparable pay and disclosure rates is deferred.
- **Privacy.** Credentials are read locally and excluded from model arguments, checkpoints and normal CLI output. Raw provider exceptions are replaced with safe messages. Keep local databases private. They contain the request, replies and listing text. A live request shares search details with Gemini and Adzuna.

## Run a live check on your machine

**This step is optional for the offline review.** Live calls may use provider quota. Start in the project root after following the [Python 3.12 setup](../../../README.md#run-the-offline-demo). For an existing Windows checkout, update the dependencies and create the local settings file only if it does not already exist.

```powershell
git pull --ff-only
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

On macOS or Linux with the virtual environment active, use `python -m pip install -r requirements-dev.txt` and `test -f .env || cp .env.example .env`. Edit the file locally.

| Setting | Source |
| --- | --- |
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) |
| `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | [Adzuna developer account](https://developer.adzuna.com/signup) |
| `GEMINI_MODEL` | Optional. The default is [gemini-3.5-flash-lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite). Choose a model with function calling available to your account. |

Use the private `.env` only. Leave the tracked [example](../../../.env.example) blank for all credentials. Environment variables take precedence. Keep keys out of chat, commit messages, screenshots and issue reports.

```powershell
.\.venv\Scripts\python.exe -m scout --check-config
.\.venv\Scripts\python.exe -m scout --live --country in --request "Data Analyst, Bangalore" --review
```

The configuration check verifies that the three fields are present without contacting the providers. The second command waits at the plan. To test the original plan choose `approve`. To try a smaller threshold choose `edit` and enter `5` for target and `14` for days. An edit approves the adjusted plan. Choose `cancel` to avoid the search or `:pause` to save it for later. Use the displayed thread ID in place of `THREAD_ID`.

```shell
python -m scout --resume THREAD_ID --live --country in
python -m scout --show THREAD_ID --json
```

Run `--resume` only for a pending prompt. The saved-results command needs no keys. On Windows, substitute `.\.venv\Scripts\python.exe` for `python`. Other supported markets are `--country us` and `--country gb`. Without `--live` a new request always uses fixtures. A missing live setting stops execution before the search.

| Local result | How to interpret it |
| --- | --- |
| `ready_for_analysis` | The unique sample met the threshold. Inspect IDs and a few source links before using it. |
| `partial_evidence` | Some listings were retained. Read the search stops and notes for the reason. |
| `no_results` | The completed permitted searches produced no qualifying listings. This does not establish zero demand. |
| `source_failed` | No usable evidence survived a provider or validation failure. Check the named service, model access, credentials or quota. |

## Reproduce the checks offline

```shell
python -Werror -m pytest -q
python -m mypy scout
python -m ruff check scout tests
python -m ruff format --check scout tests
```

| Test set | Passed | Scope |
| --- | ---: | --- |
| Earlier sprints | 106 | Routing, threaded conversations, interrupt replay, approvals, cancellations and restart safety |
| [Adzuna adapter](../../../tests/test_adzuna.py) | 36 | Request construction, filtering, duplicate identity, salary flags, privacy, pagination and retries |
| [Tool and session integration](../../../tests/test_live.py) | 30 | Real SDK and LangChain binding with local responses, rejected calls, human control, SQLite reload, CLI and recorded example |
| **Total** | **172** | **All offline** |

The integration test intercepts Google SDK generation and the Adzuna HTTP transport. It approves a plan, retrieves 50 synthetic rows, verifies the query-to-listing links, removes test credentials and reopens the result. The nine Sprint 1 examples and the Sprint 2 conversation also matched the published traces.

**Review boundary.** Other markets and individual listing quality still need review. The limited phrase parser and title dictionary can miss roles, and descriptions may be incomplete. Batch processing, salary normalisation, skill counting and demand measures belong to Sprint 4. Work stops here for review.

[Adzuna search reference](https://developer.adzuna.com/docs/search) · [LangChain Gemini integration](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai)
