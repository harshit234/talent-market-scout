# Sprint 6 · Web workspace

**Ready for review.** A hiring manager can request a brief, answer questions, approve or change the search, inspect the evidence behind a finding and download both report formats. The FastAPI application uses the existing LangGraph workflow and runs locally on a trusted computer.

[Desktop dashboard](dashboard.jpg) · [Phone layout](mobile.jpg) · [Plan approval](review.jpg) · [Sprint 5 report rules](../05/README.md)

![Dashboard showing the synthetic Austin sample, five skill frequencies and annual pay quartiles](dashboard.jpg)

## Review in five minutes

Follow the [setup instructions](../../../README.md#run-the-offline-demo) using Python 3.12. With the environment activated, run `python -m scout.web`. On Windows, `.\.venv\Scripts\python.exe -m scout.web` also works. Visit [http://127.0.0.1:8000](http://127.0.0.1:8000) on that computer.

1. **Check a finding.** The first view is a synthetic Data Analyst brief for Austin. Click the SQL bar. Seven supporting ads appear under Evidence. Expand one to inspect the posting ID, pay basis and matched terms. Change the filter to Comparable salaries to see the five ads behind the USD 90,000 median.
2. **Start an ambiguous request.** Choose **New brief → Demo → Engineer, Texas**. Keep plan review selected. Enter **Data Engineer** and **Austin, Texas** when asked. There have been zero searches so far.
3. **Test a pause.** At plan review, choose **Pause and leave**. Reopen the pending run in **Run history**. Refresh the page to check that the same decision is still pending. The server saves submitted answers. Unsubmitted form edits stay in the current page.
4. **Edit the plan.** Set the target and the lookback to 7. Select **Approve and run**. The sample contains one synthetic listing per day for ten days, so a seven-day window retains seven listings. Review the original questions, answers and changed target under **Run notes**.
5. **Download both files.** Use **Export brief** to save `brief.json` and `brief.md`. The JSON contains the complete source index and the supporting IDs for every finding. Markdown shows the report and a compact source index. Opening a saved report and downloading it use no provider quota.

![Checkpointed search plan with a seven-day window and a seven-posting target](review.jpg)

## What else to try

| Action | Expected result |
| --- | --- |
| Enter a complete request and leave plan review enabled | Skip clarification and go straight to approval. |
| Cancel the proposed plan | The run records zero searches and offers no download. |
| Enter a different city in Demo | A no-results message explains the two supported Austin roles. |
| Approve a target of 12 with the sample's default 30-day window | The ten available ads produce a partial brief with a warning. |
| Edit the target and window to 3 | Descriptive pay is visible, while the recommended salary band is withheld. |
| Answer vaguely twice | The graph stops and asks for a new, clearer request. |
| Submit a plan from another tab after it was already approved | The stale approval is rejected before another search. |

The sample uses the [same synthetic postings](../../../scout/offline.py) as Sprint 5, with a fixed 1 July 2026 cutoff. Data Analyst and Data Engineer share the controlled example. The sample is a way to test the workflow. It provides no evidence about real Austin salaries or skill demand.

## Live search

Use the [private local setup](../03/README.md#run-a-live-check-on-your-machine) for `GEMINI_API_KEY`, `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Reload the workspace. Select **New brief → Live**, choose India, the United States or the United Kingdom, and enter a role and location separated by a comma. For example, try **Data Analyst, Bangalore** with India selected. A live request with missing settings stops and explains the setup.

Live mode starts with a target of 50 unique ads and a 30-day window. The plan lists permitted alternatives. A manual window change applies to all planned titles. The target controls when retrieval stops, so the final page may take the sample above the target. Review is enabled by default. Turning it off authorises retrieval once the scope is clear. Live calls consume provider quota.

The browser receives a configuration flag. Provider credentials stay on the server. GitHub Actions uses the repository's existing secrets in the live step only. Local runs require their own configuration.

## Architecture

The [FastAPI routes](../../../scout/web.py) translate form submissions into [Sessions](../../../scout/sessions.py) calls. The [browser](../../../scout/static/app.js) renders typed results. LangGraph decides when to clarify, broaden, stop, analyse and generate the report.

```mermaid
flowchart TD
    A[New request] --> B{Scope clear?}
    B -->|No| C{Replies left?}
    C -->|Yes| D[Pause for answers]
    D -->|Resume| B
    C -->|No| E[Needs input]
    B -->|Yes| F{Plan review?}
    F -->|Yes| G[Pause for review]
    G -->|Cancel| H[Stop]
    G -->|Approve or edit| I[Bounded search]
    F -->|Off| I
    I --> J{Usable postings?}
    J -->|No| K[Show stop reason]
    J -->|Yes| L[Analyse and verify]
    L --> M{Verified brief?}
    M -->|No| N[Withhold downloads]
    M -->|Yes| O[Show report and exports]
```

| Browser operation | HTTP contract | Server behaviour |
| --- | --- | --- |
| Open workspace | `GET /api/workspace` | Return configuration status, local history and the verified example. |
| Submit request | `POST /api/runs` | Accept request, optional country and review choice. Start a new thread. |
| Open an existing thread | `GET /api/runs/{id}` | Read the checkpoint with no model or jobs call. |
| Answer or review | `POST /api/runs/{id}/resume` | Validate the interrupt ID and reply, then resume the original thread. |
| Export | `GET /api/runs/{id}/brief.json` or `brief.md` | Serve only an existing verified brief. |

The overview shows at most five skills. Recommendations use the top three under the Sprint 5 rules. The charts and evidence filters use the stored posting IDs, counts, verified skill quotes and pay quartiles. The JSON and Markdown downloads reuse the original brief. If some evidence is missing, the interface marks partial coverage and links to the warnings.

## Verification

The [13 December 2026 GitHub Actions run](https://github.com/harshit234/talent-market-scout/actions/runs/49071274865) passed on [revision b0d4278](https://github.com/harshit234/talent-market-scout/commit/b0d42780833773967345c10eecc73af3ebc391a6). All **349 tests** passed, including 26 new cases. Formatting, lint and strict type checking also passed. The offline Chromium journey passed at all five widths. The separate live web API check ran **Data Analyst, Bangalore** against Gemini and Adzuna. Gemini selected the summary highlights, all 50 linked ads were reviewed for skills, both file formats matched the saved report and a repeated approval returned HTTP 409. The check verifies the workflow programmatically. It does not audit every listing by hand.

| Check | Coverage |
| --- | --- |
| [Web API tests](../../../tests/test_web.py) | 25 cases for sample parity, restart, scope, edits, coverage, input validation, profile isolation and exports |
| [Simulated live approval](../../../tests/test_live.py) | A mocked Gemini and Adzuna run verifies the plan gate, one retrieval, safe readback and rejected repeat approval |
| [Browser smoke test](../../../tests/browser_smoke.py) | Chromium at 320, 390, 768, 1,024 and 1,410 pixels, with a full interaction path, real downloads and a check for unexpected external requests |
| [Live check](../../../scripts/check_live_web.py) | In-process FastAPI client with provider credentials, an edited target of one, a one-page cap per query, validated downloads and stale approval rejection |

Run the offline checks from the project root with the environment activated.

```shell
python -Werror -m pytest -q
python -m ruff check scout scripts tests
python -m ruff format --check scout scripts tests
python -m mypy scout scripts
```

The browser smoke test is optional and separate from pytest. In a clean demo environment without credentials, start the server. From a second terminal, install the browser test dependency, install Chromium if needed, then run the journey.

```shell
python -m pip install playwright==1.62.0
python -m playwright install chromium
python tests/browser_smoke.py
```

The [workflow](../../../.github/workflows/sprint6-web.yml) uses the runner's installed Chrome. Its live check reports fixed labels and aggregate counts. It discards temporary checkpoints and does not publish live listings.

## Boundaries and review

- The web server listens on `127.0.0.1:8000`. Public deployment, authentication for multiple users and team sharing are outside this local release.
- A browser profile has a random HTTP-only cookie lasting 30 days. The web app uses a separate SQLite file per profile in `.scout/web`. Clearing the cookie or using a different browser can disconnect the history from that profile. Local files remain on disk. Keep them private.
- The workflow is synchronous. Keep the page open while a live search runs. Resume is supported at clarification and plan review. Restarting midway through a provider call is outside this sprint's guarantees.
- The Inter font subsets are served locally under the [SIL Open Font License](../../../scout/static/OFL.txt). The page uses local scripts, icons and illustrations.

**Review gate.** Please review the form, plan pause, evidence drill-down and exported files before Sprint 7 begins. The next planned sprint covers failure recovery, large samples and evidence checks.
