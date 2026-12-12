# Sprint 4 review · Market analysis

This sprint turns collected listings into a countable sample. A hiring manager can inspect demand, recency, hiring employers, advertised pay and skill mentions. Each result includes the contributing posting IDs. The brief and hiring outlook are reserved for Sprint 5.

[Project setup](../../../README.md) · [Synthetic evidence](trace.json) · [Retrieval review](../03/README.md) · [Architecture](../00/Talent_Market_Scout_Sprint_0.pdf)

## Live result on 12 December 2026

The [successful GitHub Actions run](https://github.com/harshit234/talent-market-scout/actions/runs/49001978249) searched Adzuna for **Data Analyst, Bangalore, India**. Gemini selected the query and extracted skills from the returned excerpts. All 250 offline tests passed in the same job.

| Observation | Live result |
| --- | --- |
| Unique relevant ads | 49 from 43 distinct employer names |
| Posted within seven days | 14 of 49 dated ads, or 28.6% |
| Disclosed pay | 6 of 49 ads, or 12.2% |
| Comparable annual INR figures | 0, so no defensible median or quartiles |
| Skill coverage | 49 of 49 ads across batches of 40 and 9 |
| Extraction | 2 calls, no provider errors, no invalid batches, 81 distinct skill labels after alias matching |

The workflow checks four fixed labels for regressions. SQL appeared in four ads, Python in two, Power BI in one and Excel in none of the verified extractions. These are selected checks. The full ranking appears in a local analysis run. Counts reflect the excerpts available during this test and may understate requirements in full job descriptions. Individual ads were not manually audited. The public workflow does not retain a listing dataset.

## Try it without credentials

After installing the Python 3.12 dependencies from the project root, run these commands. In Windows PowerShell, use `.\.venv\Scripts\python.exe` in place of `python` if the environment is inactive.

```shell
python -m scout --demo analysis
python -m scout --demo analysis --json
```

The [saved example](trace.json) contains **synthetic** Data Analyst ads for Austin, Texas. It uses a scripted skill extractor so that you can audit a known result without a model account.

| Question | Result | How to check it |
| --- | --- | --- |
| How many listings qualified? | 10 | Compare `metrics.demand.posting_ids` to the IDs kept in `searches[].added_ids`. |
| How recent were they? | 7 of 10 in the last seven days | Compare `posted_at` to the fixed UTC cutoff in `metrics.demand.as_of`. |
| Who was hiring? | Sample Labs 4, Sample Data 3, Sample Metrics 3 | Look up each employer's `posting_ids` under `metrics.demand.employers`. |
| Who disclosed comparable pay? | 5 of 10 | Inspect `metrics.pay.observations`. Ad 06 has a prediction and ads 07–10 have no usable pay. |
| What was the annual median? | USD 90,000 | The five midpoints are 70,000, 80,000, 90,000, 100,000 and 110,000. The middle 50% spans 80,000–100,000. |
| Which skills appeared most? | SQL 7, Python 6, Excel 4, Power BI 4, PostgreSQL 3 | Follow a ranked skill to the matching `source_id` in `batches`. Each match specifies the original field, zero-based start and exact quote. |

**One useful audit.** In `fixture:01`, both “Postgres” and “PostgreSQL” occur. There is one PostgreSQL match for that listing. In `fixture:05`, SQL appears twice and contributes one vote. Rankings count distinct ads. The percentages and salaries above are synthetic test expectations.

## Run with Gemini and Adzuna

Configure the [three existing settings](../03/README.md#run-a-live-check-on-your-machine) in a private local environment. Repository secrets are available to GitHub Actions only. The CLI checks local settings before the run.

```shell
python -m scout --check-config
python -m scout --live --country in --request "Data Analyst, Bangalore" --review --analyse
```

Choose `approve`, `edit` or `cancel`. The analysis choice is saved at intake. Omitting `--analyse` keeps the Sprint 3 retrieval-only behaviour. Use `:pause` to leave a prompt for later. Replace `THREAD_ID` below with the printed identifier. Resume only pending prompts and use the same country. Reading a saved thread requires no credentials.

```shell
python -m scout --resume THREAD_ID --live --country in
python -m scout --show THREAD_ID --json
```

With analysis enabled, Gemini receives a batch-local row number, job title and description excerpt for each listing. The prompt treats these fields as untrusted text. The extractor has no jobs tool. Search credentials, provider IDs and listing URLs are excluded from its structured input. Excerpts can still contain identifying text. Keep the SQLite database and raw JSON private. Live runs consume provider quota.

## How the workflow handles large samples

```mermaid
flowchart TD
    A[Retrieval finished] --> B{Any evidence?}
    B -->|No| C[Return search status]
    B -->|Yes| D{Analysis requested?}
    D -->|No| E[Return listings]
    D -->|Yes| F[Partition ads]
    F --> G[Send each batch]
    G --> H{Valid rows?}
    H -->|Malformed or transient error on first try| I[Retry once]
    I --> H
    H -->|Yes| J[Check exact excerpts]
    H -->|Failed| K[Record failed IDs]
    J --> L[Merge by batch ID]
    K --> L
    L --> M[Compute global metrics]
    M --> N{Complete retrieval and batches?}
    N -->|Yes| O[Analysed]
    N -->|No| P[Partial analysis]
```

1. [The graph](../../../scout/graph.py) accepts either the full sample or a partial sample that has exhausted its search options. Cancellation, a failed source without evidence and zero matches never trigger analysis.
2. [Partitioning](../../../scout/skills.py) limits each dispatch to 40 ads and 48,000 bytes of encoded row data. This byte budget is a conservative size guard, not an exact model token count. The first 240 title characters and 3,200 description characters are eligible. Each shortened ad is identified in `truncated_ids`.
3. LangGraph `Send` dispatches the batches. At most two model extractions run concurrently per graph. [Gemini](../../../scout/live.py) supplies structured rows with up to 20 skill mentions per ad. The row set must match the input exactly. There are at most two attempts per batch or query selection. A malformed reply can receive one correction. A transient connection, timeout or server error can instead use the remaining attempt after a two-second wait. Access, quota and rate-limit errors stop that call. Failed batches retain a safe error category and the affected IDs in `failed_ids`.
4. Each skill must match a whole term within its own excerpt. “SQL” inside “MySQL” is rejected. Aliases are resolved after matching, so the saved quote always uses the original spelling. The model can still misinterpret a negation or miss a skill in a truncated ad.
5. [The reducer](../../../scout/state.py) accepts identical replays and rejects conflicting results for the same batch key. [Aggregation](../../../scout/metrics.py) requires an exact partition of the sample and verifies quotes again. Python recomputes all statistics from individual records. Missing skill batches reduce skill coverage while leaving demand and pay intact.

## Calculation rules

**Demand.** The volume is the number of unique relevant ads retrieved. It does not measure all vacancies or candidate supply. The latest recorded search timestamp anchors a rolling seven-day window inclusive of the boundary. Invalid, future or timezone-free dates are excluded from the recency denominator. With no eligible dates the share is unavailable. Employer names are grouped by case and whitespace. Missing and recognised placeholder employers remain in the sample but drop out of the employer ranking. Ties are alphabetical.

**Compensation.** [Pay calculations](../../../scout/pay.py) record the IDs behind both counts. Disclosure and comparison percentages both use the entire sample as their denominator.

- An explicitly non-predicted positive bound can count toward disclosure. Estimated salaries are excluded. With incomplete metadata, the parser can use a single labelled salary expression such as “CTC 8–12 LPA” or “Salary £60,000 per year”. It saves the matched text. It does not infer an annual period from a number's size.
- A fixed amount or complete, ordered range needs a supported period and the market currency. The comparison currencies are INR for India, USD for the US and GBP for the UK. A dollar sign is interpreted as USD. There is no exchange-rate conversion. Pay observations include exclusions such as `open_range`, `missing_units` and `other_currency`.
- For each qualifying range, average the endpoints and annualise the midpoint. Monthly pay uses 12 months and weekly pay uses 52 weeks. Only verified full-time hourly ads qualify. Stated weekly hours are multiplied by 52. Missing weekly hours use 40 × 52 and set `hours_assumed`. Annual midpoints are rounded to cents.
- Compute quartiles on the complete set of annual midpoints using linear interpolation at zero-based position `(n − 1) × p`. For one comparable record all three values coincide. Zero comparable records produce unavailable percentiles. Fewer than five trigger a caution. These are descriptive statistics. No recommended salary band is generated here.

**Skills.** Each posting can contribute once to a canonical skill. The ranking retains every supported skill and its posting IDs. The terminal shows the leading five. Skill coverage measures how many listings returned a validated model row, including empty skill arrays. It does not measure the model's recall. A source excerpt is evidence for a mention, not proof of a hiring requirement.

## What the live test caught

The first GitHub Actions check stopped before a search. On a rerun, the graph retrieved 49 ads and retained their pay and demand results when the skill batches failed. A [diagnostic run](https://github.com/harshit234/talent-market-scout/actions/runs/49001783658) classified both extraction failures as schema errors. The SDK mock had accepted a more complex response schema than the live provider would accept.

The [Gemini adapter](../../../scout/live.py) now sends a compact schema containing row numbers and skill strings. The application still validates each response against the strict local Pydantic model and checks the text against each posting. The SDK test also inspects the transmitted schema. The workflow suppresses skill counts when coverage is incomplete so failed extraction cannot look like zero demand for a skill.

## Verification and review boundary

```shell
python -Werror -m pytest -q
python -m mypy scout scripts
python -m ruff check scout scripts tests
python -m ruff format --check scout scripts tests
```

| Checks | Passed | What they demonstrate |
| --- | ---: | --- |
| Earlier sprint regression suite | 172 | Routing, approval, persistence, tool validation and retrieval |
| [Pay rules](../../../tests/test_pay.py) | 41 | Prediction flags, incomplete ranges, periods, currencies, Indian notation and percentiles |
| [Analysis graph](../../../tests/test_analysis.py) | 27 | Concurrent batches, stable merging, duplicate IDs, evidence checks, failures and trace reproduction |
| [New CLI and SDK checks](../../../tests/test_live.py) | 10 | Approval, SDK binding with local replies, saved output, flags, service errors and redaction |
| **Total** | **250** | **Offline tests on Python 3.12** |

The large synthetic run passed 201 unique ads and a repeat of the first ad into the graph. Six batches of 40, 40, 40, 40, 40 and 1 yielded a global median of USD 60,000. A separate forced failure retained 41 pay records and reported 40 of 41 ads reviewed for skills. The earlier nine scripted traces and Sprint 2 restart trace also matched their saved results.

The [live workflow](../../../.github/workflows/sprint4-live.yml) runs the offline suite first. It uses existing repository secrets in one isolated step on `main` and prints only aggregate counts and fixed skill labels. The test targets one matching listing and caps retrieval at one page per query. It keeps the entire qualifying page. To repeat it, select **Actions → Sprint 4 live analysis → Run workflow**. Repeating the check consumes provider quota.

**Review before Sprint 5.** Inspect an example pay exclusion, verify one skill quote against its source and decide whether the disclosed hourly assumption and conservative treatment of missing units suit the brief.
