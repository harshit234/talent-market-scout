# Sprint 5 · A traceable hiring brief

**Ready for review.** A hiring manager can now read the outcome, check the supporting ads and export both formats from the same saved run. This sprint adds the brief to the existing LangGraph workflow. The web interface is scheduled for Sprint 6.

[Open the Markdown brief](brief/brief.md) · [Inspect the JSON](brief/brief.json) · [See the questions and answers](brief-clarified/brief.md) · [Inspect the clarified JSON](brief-clarified/brief.json)

## Live verification

The [final GitHub Actions run](https://github.com/harshit234/talent-market-scout/actions/runs/49067364276) passed on 13 December 2026 using Gemini and Adzuna for **Data Analyst, Bangalore, India**. It exercised [this code revision](https://github.com/harshit234/talent-market-scout/commit/a36623a2f4c6ba65b7c0a6d2a3fd7e84eb4ce731). These results describe one retrieved page.

| Check | Observed result |
| --- | --- |
| Volume | 50 unique listings with links, 45 distinct employer names |
| Recency | 16 of 50 dated ads appeared in the previous seven days (32%) |
| Pay | 5 of 50 disclosed pay (10%). Zero comparable annual INR figures. The brief withheld the median and recommended band. |
| Skill extraction | All 50 ads reviewed across batches of 40 and 10. Two calls, 52 distinct verified skill labels and one unsupported mention discarded. |
| Selected skill checks | SQL appeared in 4 ads, Python in 2, Power BI in 2 and Excel in 0 verified extractions. These four fixed checks do not establish the top-skill ranking. |
| Outlook | **Hard to fill**. All 50 ads had dates and named employers. Sixteen employers posted within seven days, exceeding the threshold of 15. The High tag reflects evidence coverage for this proxy. |
| Brief and exports | `brief_ready` with ten findings and a three-sentence summary. Gemini selected two highlights. The JSON round trip and Markdown comparison both passed. |

**What the live checks caught.** The [first check](https://github.com/harshit234/talent-market-scout/actions/runs/49067178502) exercised the deterministic summary fallback. The original check did not record a cause. The adapter now limits responses to available IDs and records a safe failure category. In the [next attempt](https://github.com/harshit234/talent-market-scout/actions/runs/49067364276/attempts/1), one skill batch hit a provider availability error after a retry. The graph kept the 50 listings, identified the 40 reviewed for skills and returned `partial_brief`. The integration check correctly failed its full-coverage requirement. A rerun on the same code passed.

The first and final complete checks returned 61 and 52 distinct skill labels respectively. New searches and model extractions can vary. To reproduce a specific result, reopen its saved thread. For predictable regression checks, use the offline examples below.

## Review the examples in three minutes

Both examples are synthetic. They share a controlled ten-ad sample so the effect of clarification is easy to see. They exercise the output format and the evidence rules. The two real sample runs for the final submission remain a separate milestone.

1. Open the [Data Analyst brief](brief/brief.md). The request already specifies the role and city, so there are no clarification questions. Seven ads mention SQL, six mention Python and four mention Excel. Ties are ordered alphabetically.
2. Open the [JSON](brief/brief.json) and find `skill.1`. Follow its seven `posting_ids` to `sources[].skill_quotes`. Ad `fixture:05` mentions SQL twice and counts once. The Markdown table shows up to three examples per finding. Its source index maps each short reference to a posting ID.
3. Look at `pay.range`. The five annual midpoints are USD 70,000, 80,000, 90,000, 100,000 and 110,000. The suggested starting band is USD 80,000–100,000 with a median of USD 90,000. The supporting sample is small, so confidence is Low.
4. Check the outlook. All ten ads have a date and an employer. Ten is still below the threshold of 30, so the brief identifies **Competitive** as a Low-confidence planning assumption.
5. In the [second example](brief-clarified/brief.md), “Engineer, Texas” becomes “Data Engineer, Austin, Texas”. The run notes record both questions and their answers.

## Run it yourself

Use the [Python 3.12 setup](../../../README.md#run-the-offline-demo). The following commands work in a terminal with the environment activated. On Windows you can also replace `python` with `.\.venv\Scripts\python.exe`.

```shell
python -m scout --demo brief --export .scout/clear
python -m scout --demo brief-clarified --export .scout/clarified
python -m scout --demo brief --json
```

Each export writes `brief.md` and `brief.json` into a directory you choose. Existing files with either name are protected. The `--json` switch prints the full run, including the nested `brief`, postings and batch evidence. The standalone JSON contains the brief and its source index.

For a live run, configure the [existing three provider settings](../03/README.md#run-a-live-check-on-your-machine) in your private local environment. The credentials already stored in GitHub Actions are available to the live workflow. They are never downloaded by the CLI.

```shell
python -m scout --check-config
python -m scout --live --country in --request "Data Analyst, Bangalore" --review --brief --export .scout/bangalore
```

Check the proposed plan before approving. Enter `:pause` to stop at a question or review prompt. Replace `THREAD_ID` with the printed identifier and keep the original country when resuming. The export destination is local to each invocation.

```shell
python -m scout --resume THREAD_ID --live --country in --export .scout/bangalore
python -m scout --show THREAD_ID --export .scout/review-copy
python -m scout --show THREAD_ID --json
```

The first command continues a paused run. The other two read the saved result without contacting providers. The default target is 50 unique listings over 30 days. The target is a stopping threshold, so a page may take the count above it. Keep the checkpoint database, full trace and any live exports private. They can contain your original request, responses, listing excerpts and provider URLs.

## What LangGraph controls

The [graph](../../../scout/graph.py) retains the two clarification rounds, optional review and at most three search rounds. A new `--brief` request enables the existing analysis path. A conditional edge after `merge_metrics` decides whether to return metrics or invoke `write_brief`. There is no edge from the brief back to search.

| Condition | Result |
| --- | --- |
| Request unresolved, cancelled, no results or source failure without evidence | The existing stop reason is preserved. No report is fabricated. |
| Retrieved ads or skill extraction are incomplete | `partial_brief` shows the usable findings, coverage and warnings. A failed skill batch contributes no votes. |
| Computed metrics disagree with retained evidence | `verification_failed` withholds the brief. |
| Gemini returns an invalid choice or the summary call fails | A fixed summary uses verified facts. Run notes show `fallback` and a safe reason. |
| All required evidence checks pass with complete coverage | `brief_ready` can be read or exported from the thread. |

The [brief builder](../../../scout/brief.py) recomputes metrics from the retained postings and verified skill matches. In live mode the [Gemini adapter](../../../scout/live.py) gets one tool-free call to choose one or two finding IDs. The first sentence always identifies the sample, role and location. Python appends the selected sentences verbatim from the validated findings. The model cannot introduce a salary, edit a count, choose the outlook or start another search. Offline runs use a fixed template. If selection fails, the fallback uses volume, the leading skill or recency, and pay availability.

## How to interpret confidence and recommendations

**Confidence measures support within this sample.** It is a reporting convention. It gives no probability of hiring success and no guarantee of market coverage.

| Supporting unique ads | Starting label | Interpretation |
| --- | --- | --- |
| 0–9 | Low | A few ads can change the interpretation. Missing evidence is explicitly labelled. |
| 10–29 | Medium | The pattern repeats, but it remains sensitive to sample composition. |
| 30 or more | High | The finding has wider support across the retrieved postings. |

The [shared rules](../../../scout/evidence.py) lower confidence one level when retrieval is partial or fewer than half the ads are usable for that measure. The downgrade applies once and stops at Low. Each finding records its own support and denominator. Recency uses dated ads, employer shares use named employers, skill frequency uses successfully reviewed ads and pay disclosure uses the whole sample.

- **Title and skills.** Use the confirmed title and up to three of the most frequently verified skills. Each ad gets one vote per canonical skill. A mention alone cannot establish that a skill is mandatory.
- **Salary.** Calculate inclusive quartiles from comparable annual amounts in the same currency. A closed range contributes its midpoint. Predictions and amounts with ambiguous units are excluded. With fewer than five comparable ads, descriptive figures can still appear but the recommended band is `null`. At five or more, the middle 50% gives a starting range less sensitive to extremes. See the [pay rules](../04/README.md) for annualisation and exclusions.
- **Hiring outlook.** Count distinct employer names with at least one ad in the seven days ending at the retrieval timestamp. Require at least 30 ads with both a valid date and named employer, covering at least 80% of the sample. This reduces the effect of missing employer data and repeat ads. Below either gate, return **Competitive** with Low confidence and explicitly mark the assumption.

| Distinct employers active in seven days, after the coverage checks | Outlook |
| --- | --- |
| 0–4 | Favourable |
| 5–14 | Competitive |
| 15 or more | Hard to fill |

These are planning thresholds from the architecture review. Employer activity is an indirect signal of competing demand. It cannot establish candidate supply, vacancy counts across the entire market or time to hire. Newly posted ads can be overrepresented on a date-sorted page.

## Verification and limits

The [Pydantic contract](../../../scout/report.py) checks source IDs, supporting counts, denominators, summary references, skill quotes, salary quartiles, confidence and the employer activity behind the outlook. The [renderer](../../../scout/render.py) escapes untrusted Markdown cells, rechecks links and writes both files from the same validated object. Source links can expire. The checks verify the available listing data programmatically. A person has not audited each live advertisement.

```shell
python -Werror -m pytest -q
python -m ruff check scout scripts tests
python -m ruff format --check scout scripts tests
python -m mypy scout scripts
```

**323 tests passed** with warnings treated as errors. The previous suite covered 250 cases. Sprint 5 adds 68 [brief tests](../../../tests/test_brief.py) and five additional [integration cases](../../../tests/test_live.py). Cases cover the exact confidence and outlook boundaries, duplicate employers, insufficient pay, forged summary text, changes to a plausible pay band, missing sources, failed batches, secret-safe errors, pause and resume, readback without API keys and protected export paths. Ruff checks, formatting and strict type checking also passed.

The [GitHub workflow](../../../.github/workflows/sprint5-live.yml) runs the offline suite before exposing the three existing repository settings to one step on `main`. The [live verifier](../../../scripts/check_live_brief.py) caps each query at one provider page and sets the target to one so the first qualifying page ends retrieval. It retains the whole matching sample, exports both files into a temporary folder, reads the JSON back and compares the rendered Markdown. It also checks source coverage. Public logs contain aggregate counts and fixed diagnostic labels. No live brief or raw listing is uploaded. A manual rerun from **Actions → Sprint 5 live brief** consumes provider quota.

## Review decision

Review the summary, pay cutoff, confidence rules and outlook assumption in the examples above. Sprint 6 will expose this same workflow through a web interface with clarification, plan review and downloads after approval.
