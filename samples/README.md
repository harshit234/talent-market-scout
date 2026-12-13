# Two searches, two different decisions

These examples came from [The Adzuna API](https://www.adzuna.co.uk/) in a [single GitHub Actions run](https://github.com/harshit234/talent-market-scout/actions/runs/49149941749) on **13 December 2026 UTC** (14 December in India). Both use Gemini for tool selection, skill extraction and summary selection. The JSON contains all source IDs. The Markdown links up to three examples per finding. Links may expire as ads close.

| Request | Decision | Market brief | Evidence | Questions and retrieval |
| --- | --- | --- | --- | --- |
| Data Analyst, London | Search immediately | [Markdown](clear/brief.md) | [JSON](clear/brief.json) | [Run](clear/run.json) |
| Engineer, Texas | Ask, resume and widen the date window | [Markdown](clarified/brief.md) | [JSON](clarified/brief.json) | [Run](clarified/run.json) |

## London · What supports the salary band?

The first search returned 50 eligible ads. Thirty disclosed pay. Twenty-three of those lacked usable units, two had an open range, and **five** supported an annual midpoint in GBP. The other 20 ads contained estimates that the calculation excludes.

| Source in the brief | Annual midpoint |
| --- | ---: |
| S42 · Trainee Data Analyst | £20,500 |
| S43 · Data Analyst | £47,500 |
| S8 · Systems Data Analyst | £60,000 |
| S25 · Senior Data Analyst | £80,000 |
| S27 · Senior Data Analyst | £80,000 |

The middle value is **£60,000**. The second and fourth values give £47,500 and £80,000. The software suggests that interval with low confidence. Before quoting it to a client, separate trainee and senior jobs and check whether S25 and S27 advertise the same vacancy. Both have the same employer and salary, but different IDs. The app counts distinct ads. A repost can still appear twice.

To trace this yourself, locate `pay.range` in [brief.json](clear/brief.json). Join its `posting_ids` to `sources[].source_id` and inspect `pay_quote` and `annual_midpoint`. The [retrieval record](clear/run.json) identifies the query that added each ID.

## Austin · What changed after the pause?

The agent asked “Which role or discipline do you mean?” and “Which city or wider area should we search?” **No searches had run.** The [capture script](../scripts/capture_samples.py) supplied the scripted answers “Data Engineer” and “Austin, Texas” to the pending interrupt on the same SQLite thread. The dashboard accepts these answers interactively.

| Window | Raw | Excluded | Duplicates | New |
| --- | ---: | ---: | ---: | ---: |
| 30 days | 50 | 33 | 0 | 17 |
| 60 days | 50 | 34 | 13 | 3 |

The two windows yielded **20 distinct ads** against a target of 30. Both permitted queries had been used. Eight ads disclosed pay, all missing units needed for comparison. Twelve had predicted figures. The brief leaves the salary band empty and marks “Competitive” as a low-confidence planning assumption. Ask for a budget before drafting the ad.

## Verify or repeat

Run `python -m pytest -q tests/test_samples.py` after [setup](../README.md#run-the-offline-demo). It checks both Pydantic reports, their Markdown, query fingerprints, counts, source links and the two decision paths without contacting either provider.

For fresh data use `python -m scripts.capture_samples .scout/fresh` with credentials configured and a new output folder. Add `--case clear` or `--case clarified` for just one. The command uses provider quota. Both sample runs cap each query at one page of 50 rows, target 30 unique ads and skip optional plan approval. The target is checked after a whole page. Default interactive live runs allow five pages per query and target 50. Results, skill selections and rankings can change.

The snapshots retain short evidence strings and provider links with query parameters removed. Raw descriptions, credentials and checkpoint databases stay out of the repository. The [capture workflow](../.github/workflows/sample-runs.yml) stages reports for review on a manual main-branch run or a change to that workflow on main. It cannot commit to the repository.
