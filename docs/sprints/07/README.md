# Sprint 7 · Reliability and stress testing

**Ready for review.** This sprint tests what happens when the market is thin, the provider refuses requests, only some ads can be analysed or a saved claim changes. The workflow still uses LangGraph conditional edges, the two human pauses and the existing search budget.

[Benchmark results](stress.json) · [Reproduce the workload](../../../scripts/stress.py) · [Reliability tests](../../../tests/test_reliability.py) · [Browser walkthrough](../06/README.md)

## Review results

[GitHub Actions](https://github.com/harshit234/talent-market-scout/actions/runs/49128318097) passed **415 offline tests**, including 66 new cases, on [revision 362dc76](https://github.com/harshit234/talent-market-scout/commit/362dc7678a29e013a63ffcf85952f1ef25878550) on 13 December 2026. Ruff and mypy passed. Chromium exercised the offline dashboard at widths of 320, 390, 768, 1,024 and 1,410 pixels.

The [live API check](../../../scripts/check_live_web.py) submitted **Data Analyst, Bangalore** through FastAPI. It verified that the graph waited for approval with zero searches. The test then edited the target to one and limited each query to one page. Adzuna returned 50 linked sources because the graph checks the target after processing a page. Gemini reviewed all 50 for skills and supplied the summary. The saved report matched the JSON and Markdown exports. A repeated approval returned HTTP 409. This automated check covers one role and city. There was no manual audit of individual ads.

| Scenario | Expected behaviour | Measured result |
| --- | --- | --- |
| 1,000 distinct ads plus a duplicate | Keep one copy of each posting, compute one global median and preserve results through a restart | 25 batches, 1,000 sources, USD 99,950 median, identical SQLite readback |
| 201 standard ads | Split at the row limit | Six batches, with one ad in the final batch |
| 201 long multilingual descriptions | Respect the byte limit even when fewer than 40 rows fit | 34 batches. Truncation appears in the run notes. |
| Continuous simulated Gemini HTTP 429 on 750 ads | End the calls, retain demand and pay and identify missing coverage | Two extraction attempts, 17 skipped batches, 750 ads available for pay and demand, zero reviewed for skills |
| One worker encounters a quota error on its first batch of 201 ads | Preserve completed work and isolate the next run | 81 ads reviewed for skills, 120 unreviewed. A fresh run reviewed all 201. |
| First complete Adzuna page followed by an unusable page | Keep all valid ads, stop broadening, label incomplete coverage | 50 linked sources in a partial brief in the simulated provider tests |
| Edited finding and matching edited summary | Reject the inconsistent report | All ten finding types in the published example rejected fabricated wording |

The stress samples and injected failures in the table are synthetic. They exercise the production graph and report code without making hundreds of external calls. Live verification is reported separately.

## Three failures worth reviewing

### 1. A rate limit used to leave work in the queue

In a repeatable 750-ad workload, the previous graph attempted all 19 skill batches when the provider returned HTTP 429 every time. The [graph](../../../scout/graph.py) now uses up to two LangGraph `Send` workers. Each gets a fixed list of alternating batches. The lists are finite, the reducer merges by batch ID and completion order cannot change the ranking.

An authentication, permission, quota, rate-limit or missing-model response stops further calls in that worker. It records remaining batches with zero attempts and the affected IDs. The other worker can still finish its own queue. A persistent refusal affecting both workers therefore costs two attempts in this example. Total attempts can exceed two when the other worker keeps processing batches. When extraction encounters a blocking refusal, the optional summary call is skipped and the deterministic summary carries the warning.

Malformed model output can be repaired once. A transient provider failure can instead use the same remaining attempt. An isolated failure leaves its rows out of the skill denominator. The graph keeps those listings for demand and pay. Each batch is limited to 40 rows and 48,000 UTF-8 bytes of encoded excerpts. The limit applies to encoded bytes. Token counts can vary.

### 2. A bad later page could look like an exhausted search

The [Adzuna adapter](../../../scout/adzuna.py) now checks whether an entire nonempty page is invalid before requesting another page. A broken response on page two can no longer hide behind the success of page one. A legitimate empty page remains a valid end of results. Invalid JSON, excessive JSON nesting and isolated invalid Unicode input have regression tests.

The page budget remains five pages per query, with at most one retry per page for eligible temporary failures. A long or invalid `Retry-After` stops the request. A provider outage never authorises broader queries. With no usable ads, the graph reports a source failure. With earlier evidence, it returns a partial brief and the affected search appears in run notes.

**Try the recovery path.** Start a demo Data Analyst search in Austin, Texas. During approval, set the target to 12. The demo can return only ten ads. Open **Run notes → Review a new search**. Confirm the hiring request and inspect the new plan. The form restores role, location and mode, and requires approval. It starts with the default target and window. Submitting the plan opens a new run. The earlier partial brief remains in history. No provider call is made by opening the form.

### 3. Changing a finding could bypass a structural check

Before this sprint, the validator accepted a report that replaced an employer finding with a fabricated USD 999,999 salary while retaining valid source IDs. The [report validator](../../../scout/report.py) now independently rebuilds the expected facts from the source index and checks them against [shared wording rules](../../../scout/claims.py). It verifies coverage, employer membership and order, the skill ranking represented in the report, pay eligibility and quartiles, confidence, the summary, salary guidance and the outlook reason. Live exports include `comparison_currency`. Older Sprint 5 and 6 reports can still be read when their salary sentence matches the evidence in a supported currency.

Before merging, the [skill verifier](../../../scout/skills.py) checks the exact source, offset, excerpt limit and whole term. A match for SQL inside MySQL is invalid. Direct cues such as “SQL is not required” are excluded. The graph withholds a report if metric verification fails.

**Limits.** A standalone report can establish internal consistency only. It cannot prove that its underlying source rows are authentic. Verifying the original text requires the retained listings. The language rules cover common direct English cues and can miss more complex phrasing. Coverage measures processed evidence, and cannot guarantee that every skill was found.

## Performance measurements

The same [offline driver](../../../scripts/stress.py) ran against [Sprint 6](https://github.com/harshit234/talent-market-scout/commit/01c506a0ce737f7c3e38fd9a3a2fd07ce0c776c7) and [Sprint 7](https://github.com/harshit234/talent-market-scout/commit/362dc7678a29e013a63ffcf85952f1ef25878550) in one Linux environment using Python 3.12.16. Each case had one warm-up followed by nine timed runs. The table shows medians in milliseconds. [Raw results](stress.json) include the minimum, maximum and JSON byte size.

| Distinct postings | Batches | Sprint 6 | Sprint 7 |
| --- | ---: | ---: | ---: |
| 50 | 2 | 9.7 ms | 8.5 ms |
| 200 | 5 | 24.6 ms | 21.8 ms |
| 201 | 6 | 23.8 ms | 23.2 ms |
| 750 | 19 | 87.2 ms | 71.3 ms |
| 1,000 | 25 | 131.0 ms | 100.5 ms |
| 201 with long Unicode text | 34 | 49.6 ms | 36.9 ms |

The 1,000-ad median fell by 30.5 ms in this comparison. The graph schedules fewer tasks, uses sets for batch membership and caches repeated short skill patterns and aliases. The experiment measures their combined effect with the additional validation. Machine load affects the timings. Tests assert correct output and bounded work without a millisecond pass threshold.

The timer covers an already compiled graph, a synthetic search, deterministic skill extraction, aggregation, JSON serialization and validation, and Markdown rendering. It excludes fixture construction, graph compilation, SQLite writes, provider latency and the browser. The 1,000-ad case deliberately exceeds the maximum of 750 raw rows across three live queries. It tests downstream capacity. It does not represent live retrieval throughput.

## Reproduce the checks

Use the [project setup](../../../README.md#run-the-offline-demo) and activate the environment. The following commands need no credentials.

```shell
python -m scripts.stress --repeats 9
python -m scripts.stress --sizes 201 --long-text --repeats 9
python -Werror -m pytest -q
python -m ruff check scout scripts tests
python -m ruff format --check scout scripts tests
python -m mypy scout scripts
```

Each case adds a duplicate ID, includes both Postgres and PostgreSQL and checks the global pay median. The driver rejects a byte-budget violation, changed repeated result, unsupported skill count or broken report round trip. To compare an older checkout using the same workload, run the Sprint 7 `scripts/stress.py` file with `PYTHONPATH` pointing to that checkout and the same interpreter.

| Test area | New cases |
| --- | ---: |
| [Graph, batch recovery, readback, pay and evidence integrity](../../../tests/test_reliability.py) | 59 |
| [Malformed pages, damaged Unicode and invalid JSON](../../../tests/test_adzuna.py) | 3 |
| [Provider integration after a successful first page](../../../tests/test_live.py) | 4 |

The [browser smoke test](../../../tests/browser_smoke.py) also checks the recovery path and retention of the original partial report. The [workflow](../../../.github/workflows/sprint7-reliability.yml) separates offline checks from one limited live check. Repeating the live step uses provider quota.

**Review gate.** Please review the recovery behaviour, evidence checks and measured limits. The approved [Sprint 8](../08/README.md) includes the final setup guide, two sample runs, write-up and demo.
