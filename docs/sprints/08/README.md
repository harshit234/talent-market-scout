# Sprint 8 · Market brief and demo

**Approved · 14 December 2026**

[Live demo on Render](https://talent-market-scout-1xrw.onrender.com) (sign-in required) · [Download the walkthrough (2:23 MP4)](https://github.com/harshit234/talent-market-scout/raw/refs/heads/main/docs/sprints/08/walkthrough.mp4) · [Read the transcript](transcript.md) · [Open the one-page write-up](write-up.pdf) · [Inspect both live runs](../../../samples/README.md)

The review starts with a practical question. Would you quote a salary range to the hiring manager? London has just enough evidence to suggest a provisional range. Austin needs a budget from the manager before publishing one.

## What changed

- Captured two searches with Gemini and [The Adzuna API](https://www.adzuna.co.uk/) on 13 December UTC. Each folder includes a readable brief, a structured report and the questions, answers and search history.
- Added seniority, work mode and comparison currency to new live requests in the dashboard and CLI. The graph keeps these choices through clarification and plan review. A recovery request can carry them forward.
- Added [offline verification](../../../.github/workflows/offline.yml) for every code or sample change on main. This checks both saved examples without using credentials and runs the installed dashboard from outside the checkout.
- Updated the [setup instructions](../../../README.md#run-the-offline-demo) for Windows, macOS and Linux. Harshit Gautam narrates the walkthrough. Embedded captions and code highlights follow the local demo and the saved London and Austin searches.

## Review the two decisions

| What to check | London · [brief](../../../samples/clear/brief.md) · [JSON](../../../samples/clear/brief.json) | Austin · [brief](../../../samples/clarified/brief.md) · [JSON](../../../samples/clarified/brief.json) |
| --- | --- | --- |
| First decision | [Data Analyst, London](../../../samples/clear/run.json) starts immediately. | [Engineer, Texas](../../../samples/clarified/run.json) pauses with zero searches. The scripted answers are Data Engineer and Austin, Texas. |
| Volume | One 30-day query yielded 50 eligible ads. | The 30-day query yielded 17. The 60-day query added three after removing 13 repeats. The result is partial at 20 of 30. |
| Pay | 30 disclosed pay. Five annual midpoints support a £60,000 median and a low-confidence £47,500–£80,000 range. | Eight disclosed pay. All lacked sufficient units for comparison. The report withholds the range. |
| Skills | Power BI appeared in 4 of 50 excerpts and SQL in 3 of 50. | Data pipelines appeared in 5 of 20 excerpts. |
| Hiring outlook | 11 active employers among 49 qualifying ads support a Competitive rating. | With only 20 qualifying ads, Competitive is a low-confidence assumption. |
| Before acting | Separate seniority levels and check possible reposts S25 and S27. | Ask the manager for a budget and inspect more ads before estimating pay. |

The [capture script](../../../scripts/capture_samples.py) limits each query to one page of 50 and targets 30 distinct ads. The target is checked after a full page, so London returned more than 30. Interactive live runs default to a target of 50 and allow up to five pages per query. Counts describe retrieved ads. The same vacancy can be advertised more than once.

**Trace a figure.** In the London JSON, find `pay.range` and match its `posting_ids` to `sources[].source_id`. Read the pay quotes and sort the annual midpoints. The third of the five values is £60,000. Find each ID in `searches[].added_ids` in the run record. This links the published number to the query that collected the ad, even after its external link expires.

## How the application works

The [LangGraph workflow](../../../scout/graph.py) uses [conditional edges](../../../scout/routing.py) to choose the next step. The [graph diagram](../../../README.md#how-the-graph-makes-decisions) shows all exits. Python owns the order and the stop conditions. The model can choose from the current plan, propose skill matches and prioritise verified findings.

| Phase | Fields in [ScoutState](../../../scout/state.py) | What the code does |
| --- | --- | --- |
| Intake and scope | `raw_request`, `request`, `policy` | The [CLI](../../../scout/__main__.py) and [FastAPI app](../../../scout/web.py) accept a role and place. [Planning](../../../scout/planning.py) interprets the request. Policy keeps preferences and limits. |
| Clarification | `questions`, `answers` | Ask only for unresolved fields before search. [Sessions](../../../scout/sessions.py) persist a thread in SQLite. A reply must match the pending interrupt. After two unresolved replies the graph stops for input. |
| Human review | `plan`, `review` | Show the allowed queries and target when review is enabled. Approve, cancel or edit. An explicit date window replaces every proposed window, so a later search cannot silently override it. |
| Search | `round_index`, `query`, `attempts` | [LangChain binds one tool](../../../scout/live.py). The first query uses the requested title. A validated unused alternative is allowed only when evidence is thin. At most two expansions are possible. |
| Evidence | `postings`, `notes`, `status` | [Adzuna](../../../scout/adzuna.py) fetches pages. [Listing checks](../../../scout/listings.py) enforce title, place and date, then identify repeats. A failed search can preserve earlier ads. Zero matches and provider failure have different exits. |
| Analysis | `batches`, `metrics` | Up to two workers handle [skill batches](../../../scout/skills.py) of at most 40 ads and 48,000 bytes. A reducer combines results by batch key. [Metrics](../../../scout/metrics.py) count each verified skill once per ad and [pay calculations](../../../scout/pay.py) pool comparable amounts. |
| Report | `brief` | [Brief generation](../../../scout/brief.py) builds claims with source IDs. A [Pydantic validator](../../../scout/report.py) checks the numbers and wording. Both JSON and [Markdown](../../../scout/render.py) come from the same validated report. A failed check withholds the brief. |

### How to interpret the labels

- A finding starts at Low with fewer than 10 supporting ads, Medium at 10–29 and High at 30 or more. A partial retrieval or less than half usable coverage lowers it one level, down to Low. These labels describe the amount of supporting evidence.
- The hiring outlook needs at least 30 dated ads with named employers and at least 80% coverage. Below either threshold the report labels Competitive as an assumption. Otherwise it counts employers active in the last seven days. Fewer than five gives Favourable, 5–14 gives Competitive and 15 or more gives Hard to fill. These [rules](../../../scout/evidence.py) need calibration against actual hiring outcomes.
- Pay excludes predictions and incompatible currencies. At least five annual comparisons are required for a band. Seniority and work mode filter titles, so description-only evidence may be missed. Short excerpts can also understate skill demand.

## Reproduce the checks

1. Follow the [Python 3.12 setup](../../../README.md#run-the-offline-demo) and open the local dashboard. Start **Engineer, Texas** in demo mode. Reload at clarification, enter **Data Engineer** and **Austin, Texas**, then check for zero searches at plan review.
2. Set the target and lookback to seven each. Confirm the 60-day fallback disappears. Approve, open a skill, inspect its supporting ads and download both formats. This exercise uses synthetic data.
3. Run `python -m pytest -q tests/test_samples.py` to check both live snapshots offline. The tests reconcile all 70 source IDs with their queries and regenerate the saved Markdown from the JSON.
4. For a fresh live review, [configure credentials privately](../../../README.md#create-a-live-brief). Run `python -m scout --live --country us --request "Engineer, Texas" --review --brief`. Confirm the role and city and approve only when ready to spend provider quota. For the exact capture limits, follow the [sample instructions](../../../samples/README.md#verify-or-repeat). Live results can change.

## Verification and handoff

| Check | Result |
| --- | --- |
| [Live capture](https://github.com/harshit234/talent-market-scout/actions/runs/49149941749) | Both requests completed, including the clarification pause and the partial result. |
| [Offline CI](https://github.com/harshit234/talent-market-scout/actions/runs/49150650163) | 420 tests passed. Ruff lint and format checks and mypy passed. |
| [Browser checks](../../../tests/browser_smoke.py) | Installed package opened outside the checkout. Checked widths of 320, 390, 768, 1024 and 1410 pixels and exercised the review and download flow. |
| [Demo](walkthrough.mp4) and [technical note](write-up.pdf) | A 2 minute 23 second screen recording with English captions and a one-page PDF. |

**Sprint 8 is approved.** The dashboard is live on Render and requires reviewer credentials. The next useful evaluation would label suspected reposts and missed skills by hand, then measure deduplication precision and skill recall.
