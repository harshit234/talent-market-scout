# Talent Market Scout

Talent Market Scout turns a hiring request into a concise market brief. It searches Adzuna, removes duplicate ads and shows how many postings support each finding about demand, pay and skills. A bounded LangGraph workflow controls each step, including clarification, human review and the final hiring outlook.

[Live demo on Render](https://talent-market-scout-1xrw.onrender.com) (sign-in required) · [Watch the walkthrough (MP4, 2:23)](https://github.com/harshit234/talent-market-scout/raw/refs/heads/main/docs/sprints/08/walkthrough.mp4) · [Transcript](docs/sprints/08/transcript.md) · [One-page write-up](docs/sprints/08/write-up.pdf) · [Sprint 8 · Approved](docs/sprints/08/README.md)

## Two real searches

The [saved runs](samples/README.md) use [The Adzuna API](https://www.adzuna.co.uk/) on 13 December 2026 UTC. Each includes the user input, questions, decisions, source IDs and a brief in two formats. You can inspect them without API keys.

| Hiring request | What happened | Brief and evidence |
| --- | --- | --- |
| Data Analyst, London | The graph searched immediately. Of 50 ads, 30 disclosed pay and only five supported the £60,000 annual median. The sample mixes trainee and senior roles. | [Markdown](samples/clear/brief.md) · [JSON](samples/clear/brief.json) · [Run](samples/clear/run.json) |
| Engineer, Texas | Two questions resolved the scope to Data Engineer in Austin. A wider window added three ads to the initial 17. The brief marks the shortfall and withholds a salary band. | [Markdown](samples/clarified/brief.md) · [JSON](samples/clarified/brief.json) · [Run](samples/clarified/run.json) |

Run the [offline dashboard](#run-the-offline-demo) to try a pause and resume with synthetic data. In the captioned walkthrough, Harshit Gautam explains how the graph makes decisions using the local dashboard, code excerpts and two saved live searches. For a fresh search, [configure live mode](#create-a-live-brief).

![Talent Market Scout dashboard with a synthetic Data Analyst brief for Austin](docs/sprints/06/dashboard.jpg)

## Run the offline demo

Start with the web dashboard. The included sample runs without API credentials. Use Python 3.12. Clone the repository and enter the project folder. For an existing checkout, run `git pull --ff-only` and reinstall the updated dependencies.

```shell
git clone https://github.com/harshit234/talent-market-scout.git
cd talent-market-scout
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scout.web
```

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m scout.web
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in the same computer's browser. Choose **New brief**, try **Engineer, Texas** and answer with **Data Engineer** and **Austin, Texas**. Review the plan before searching. Use **Run history** to reopen the saved decision or report in this browser. Choose **Export brief** for Markdown or JSON.

To use real listings, [configure the three existing settings](docs/sprints/03/README.md#run-a-live-check-on-your-machine) on the server, reload the dashboard and select **Live** in a new brief. The web server listens on the local computer only. Stop it with `Ctrl+C`. For a terminal-only example, run `python -m scout --demo brief`. Run `python -m pytest -q` for the offline suite.

In the synthetic demo, seven of ten ads mention SQL. Five have comparable annual pay. The median is USD 90,000 and the middle half runs from USD 80,000 to USD 100,000. The brief marks the outlook as a low-confidence planning assumption because only ten ads qualify.

### Export the two formats

Run `python -m scout --demo brief --export .scout/demo` for a standalone `brief.json` and `brief.md`. Use a new folder for each export so an earlier review stays intact. To inspect all listings and batch evidence, run `python -m scout --demo brief --json`. On Windows, use `.\.venv\Scripts\python.exe` in place of `python`.

### Pause and resume an offline request

Start a separate interactive demo with `python -m scout --request "Engineer, Texas" --review`.

1. For the role, enter `Software Engineer`. For location, enter `Austin, Texas`.
2. Check that the proposed plan shows **zero searches**. Type `:pause` at the approval prompt. The CLI prints the resume command.
3. Reopen the terminal in the same folder and use the same Python environment. Run the printed command, replacing `python` with `.\.venv\Scripts\python.exe` on Windows if needed.
4. Choose `edit`, enter `35` for the target and `14` for the lookback. Editing approves that plan. Verify that the 60-day fallback disappeared. The demo source returns 50 fixture IDs because the target is a stopping threshold.

Use `python -m scout --show THREAD_ID --json` to inspect the saved questions, answers, plan and search history. Each request gets a fresh thread ID. The optional `--review` flag defaults to off. Without it, a clear request such as `python -m scout --request "Data Analyst, Bangalore"` goes straight through.

The local database defaults to `.scout/checkpoints.sqlite`. It contains the text you enter and any retrieved listings. Use example data and keep the database private. The [review guide](docs/sprints/02/README.md) explains the JSON interface, concurrency limits and restart tests.

## Create a live brief

If you have no `.env` yet, make a private copy of [`.env.example`](.env.example) named `.env` in the project root. Fill in `GEMINI_API_KEY`, `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` using the [setup guide](docs/sprints/03/README.md#run-a-live-check-on-your-machine). Keep the file out of Git and restart the local server. In **New brief**, select **Live**, choose the country and enter a role and location.

For the CLI, the first command checks whether the credentials are present. The second creates a plan and waits for your decision before contacting Gemini and Adzuna.

```shell
python -m scout --check-config
python -m scout --live --country in --request "Data Analyst, Bangalore" --review --brief --export .scout/bangalore
```

`--brief` includes analysis. Gemini selects an allowed search, extracts candidate skills from listing excerpts and can highlight one or two verified findings. Python verifies the evidence, computes the figures and sets the outlook. Live calls consume provider quota. Use `--analyse` alone for metrics or omit both flags for retrieval only.

The thread remembers the chosen mode. Resume with `python -m scout --resume THREAD_ID --live --country in --export .scout/bangalore`. To export an already completed brief without provider calls, use `python -m scout --show THREAD_ID --export .scout/copy`. Keep local exports private. They include your request, answers and source links.

Use `in` for India, `us` for the United States or `gb` for the United Kingdom. Keep the original `--live --country` flags when resuming. To inspect a completed run without credentials, use `python -m scout --show THREAD_ID --json`. The `searches[].added_ids` values link to `listings[].source_id`. A partial sample or failed call is labelled explicitly.

### Optional hiring preferences

In a new live request you can set seniority, work mode and comparison currency. The CLI accepts the same choices as the dashboard.

| CLI flag | Choices | Effect |
| --- | --- | --- |
| `--seniority` | `Junior`, `Senior`, `Lead`, `Principal` | Add the level to all planned titles. |
| `--work-mode` | `Remote`, `Hybrid`, `On-site` | Require the work mode in the title. An ad that mentions it only in the description can be missed. |
| `--currency` | `GBP`, `USD`, `INR` | Compare only amounts in this currency. No exchange rates are applied. |

For example, run `python -m scout --live --country gb --request "Data Analyst, London" --seniority Senior --work-mode Hybrid --currency GBP --review --brief`. Leave preferences blank for wider coverage. Resume uses the saved choices.

## Reproduce the scripted scenarios

The original [nine traces](docs/sprints/01/traces.json) remain available as repeatable offline demos. The demos do not open a database. Use the same environment’s Python executable and add `--json` for machine-readable output.

| Command | What to look for |
| --- | --- |
| `python -m scout --demo brief` | A ten-ad sample with a pay recommendation, skill ranking and outlook. |
| `python -m scout --demo brief-clarified` | The brief records how “Engineer, Texas” became Data Engineer in Austin. |
| `python -m scout --demo analysis` | Inspect the metrics without generating a brief. |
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
    N --> V{Analysis requested?}
    O --> V
    V -->|No| W[Return evidence]
    V -->|Yes| X[Extract skills in batches]
    X --> Y[Merge and compute metrics]
    Y --> Z{Brief requested?}
    Z -->|No| AA[Return metrics]
    Z -->|Yes| AB{Evidence checks pass?}
    AB -->|No| AC[Withhold brief]
    AB -->|Yes| AD[Return complete or partial brief]
```

The [47 original cases](docs/sprints/00/Sprint_0_Routing_Cases.csv) drive [tests of the actual transitions](tests/test_routing_cases.py). The [workflow tests](tests/test_workflow.py) also check independent runs, partial failures, duplicate records, invalid input and a 201-record handoff.

## Check recovery and performance

Run `python -m pytest -q tests/test_samples.py` to validate the two saved runs offline. The [full verification run](https://github.com/harshit234/talent-market-scout/actions/runs/49150650163) passed 420 tests, Ruff, mypy and a Chromium walkthrough at five screen widths. The browser test runs from outside the checkout against the installed package.

In the dashboard, start an offline Data Analyst search in Austin, Texas and set the target to 12 at approval. The demo has ten ads. On the partial brief, open **Run notes → Review a new search**. The role, location and mode carry over to a fresh request. Review the new target and window before approving. The first result stays in run history.

To repeat the [offline benchmark](docs/sprints/07/README.md#performance-measurements), run `python -m scripts.stress --repeats 9` from the repository root with the development environment active. The synthetic cases cover 50 to 1,000 postings. Timings exclude network calls, database writes and the browser.

## Current limits

The parser expects `role, location` and recognises a small set of ambiguous phrases. The CLI and local web app use separate SQLite checkpoints. Access to the files gives access to saved requests and results. The dashboard is designed for one trusted machine and has no public account system. The small title and location dictionaries can miss valid matches. The published live examples cover two cities and cap each query at one page. Reposts with different IDs can inflate volume. Job snippets can omit skills or pay. Fewer than five comparable ads means no recommended salary band. The hiring outlook uses employer activity as a proxy for competition. It cannot measure the number of candidates or predict time to hire. Counts describe the retrieved sample. Export checks establish consistency with the included source rows. They cannot authenticate those rows or recover text missing from an ad.

## Optional Render deployment

[Deploy the FastAPI dashboard to Render](https://render.com/deploy?repo=https://github.com/harshit234/talent-market-scout) using the [free service blueprint](render.yaml). This is a separate single-reviewer deployment. The local server still listens on localhost.

1. Sign in, check the repository and free plan, and enter the four private values in Render. Use a unique, randomly generated password of at least 20 printable ASCII characters for `SCOUT_PASSWORD`. Set `GEMINI_API_KEY`, `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` directly from the providers. Never commit these values.
2. After deployment, visit the assigned HTTPS address. The username is `scout`. Use the password you set. Only the health endpoint at `/healthz` is public. Use a private browser window and close it to clear cached login credentials.
3. Choose **New brief → Live → India**. Enter **Data Analyst, Bangalore** and review the plan. Approval consumes provider quota. Check the source postings and download both exports.
4. Save reports before leaving. [Free instances](https://render.com/docs/free) sleep after 15 idle minutes and lose SQLite history on sleep, restart or redeployment. Use this for short reviews with non-sensitive requests. Automatic code deployment is disabled. Redeploy manually for updates and suspend the service after the review.

## Delivery plan

| Sprint | Review milestone | Status |
| --- | --- | --- |
| 0 | Architecture, state schema and routing decisions | Approved |
| 1 | Compiled StateGraph, typed state and offline routing tests | Approved |
| 2 | Clarification, checkpointed resume and optional plan review | Approved |
| 3 | Model-bound jobs tool, relevance filtering, deduplication and bounded retries | Approved |
| 4 | Batch analysis, pay normalization, skill counts and demand metrics | Approved |
| 5 | Validated brief, evidence links, confidence labels and outlook | Approved |
| 6 | Web interface, human input and report downloads | Approved |
| 7 | Failure recovery, large samples and evidence checks | Approved |
| 8 | Setup guide, two sample runs, write-up and demo | Approved |

Each sprint ends with a review of changes, verification results, limitations and the next milestone.

[Sprint 8](docs/sprints/08/README.md) · [Sprint 7](docs/sprints/07/README.md) · [Sprint 6](docs/sprints/06/README.md) · [Sprint 5](docs/sprints/05/README.md) · [Sprint 4](docs/sprints/04/README.md) · [Sprint 3](docs/sprints/03/README.md) · [Sprint 2](docs/sprints/02/README.md) · [Sprint 1](docs/sprints/01/README.md) · [Architecture](docs/sprints/00/Talent_Market_Scout_Sprint_0.pdf)
