# Sprint 1 review · A bounded LangGraph workflow

**Review decision** · Does the graph ask, search and stop at the right times? The workflow compiles and runs offline. Its 14 application nodes share 16 state fields. Four conditional edges decide how to proceed.

[Run locally](../../../README.md#run-the-offline-demo) · [Nine recorded traces](traces.json) · [Original decision table](../00/Sprint_0_Routing_Cases.csv) · [Sprint 0 architecture](../00/Talent_Market_Scout_Sprint_0.pdf)

## A three-minute walkthrough

### 1. Check the direct route

Run `python -m scout --demo clear`. The parser recognises “Data Analyst, Bangalore”. The graph visits `scope` once and skips `ask`. The review node checks the policy and proceeds without requesting approval. The offline source returns 50 IDs. The last node, `analyse`, records `ready_for_analysis`. No statistics or recommendations have been computed.

### 2. Check ambiguity

Run `python -m scout --demo ambiguous`. The fixture parser treats “Engineer” and “Texas” as unresolved. The graph prepares a question about discipline and another about geographic scope. With no scripted answer, it returns `clarification_required` and ends after three nodes. There are zero searches.

Run `python -m scout --demo clarified` to see the same initial request with one scripted reply. The graph checks the scope again and uses “Software Engineer” and “Austin, Texas”. This is a separate invocation. Sprint 2 will introduce checkpointed pause and resume.

### 3. Challenge the search limit

Run `python -m scout --demo sparse --json`. The target is 50 unique records. These IDs are synthetic.

| Search | Query in Bangalore | Days | Returned IDs | Added | Total |
| --- | --- | ---: | --- | ---: | ---: |
| 1 | Data Analyst | 30 | 1, 2, 3, 4 | 4 | 4 |
| 2 | Analytics Specialist | 30 | 4, 5, 6 | 2 | 6 |
| 3 | Data Analyst | 60 | 6, 7 | 1 | 7 |

The second search repeats ID 4, and the third repeats ID 6. The graph retains seven records and returns `partial_evidence`. In test S38, there is even an unused fourth query. The limit still wins.

## Why the graph stops

| Decision | State read | Result |
| --- | --- | --- |
| `after_scope` | Questions and number of replies | A resolved request proceeds, including one resolved on its second reply. Otherwise ask again or stop with `needs_input`. |
| `after_ask` | Run status | A missing scripted reply ends this demo. A supplied reply goes back through scope validation. |
| `after_review` | Review policy, action and target | A disabled review, approval or positive target edit allows the search. Cancellation and missing or invalid decisions stop it. |
| `after_fetch` | Latest error, cumulative ID count, target, round and unused queries | Failure takes priority, then target completion, then permitted expansion. Otherwise the graph returns partial evidence or no matches. |

Each trip through the clarification loop consumes one reply. Each search expansion increments the round exactly once. Neither loop can execute indefinitely. A source error never spends a search expansion. Even a failure with 50 usable IDs produces a partial result, because the collection was interrupted.

## Where to look in the code

| File | Responsibility |
| --- | --- |
| [state.py](../../../scout/state.py) | Defines the typed state, strict Pydantic records, input validation and clean initial values. |
| [routing.py](../../../scout/routing.py) | Keeps the four decisions and unused-query check separate from I/O. |
| [graph.py](../../../scout/graph.py) | Connects nodes, applies validated target edits, merges posting IDs and records stop reasons. |
| [offline.py](../../../scout/offline.py) | Supplies fixed answers, queries and records through the Steps interface. No provider is connected. |
| [__main__.py](../../../scout/__main__.py) | Defines nine scenarios and collects node names and final values from LangGraph’s event stream. |
| [test_routing_cases.py](../../../tests/test_routing_cases.py) | Builds scenarios from the original CSV and compares the actual next node with the expected route. |
| [test_workflow.py](../../../tests/test_workflow.py) | Checks multi-step behaviour, invalid inputs, run isolation and the JSON command. |
| [pyproject.toml](../../../pyproject.toml) and [requirements-dev.txt](../../../requirements-dev.txt) | Define the package, CLI, tool settings and pinned dependencies for reproducing the checks. |

## State ownership

| Fields | Update rule |
| --- | --- |
| `raw_request`, `policy` | Only the raw request comes from the public graph input. A fixed policy sets the target, initial window and review requirement. |
| `request`, `questions`, `answers` | Scope replaces the interpreted request and open questions. Each scripted reply appends once. |
| `plan`, `review`, `query` | The plan contains ordered queries and a target. Review can change the target. The active query skips variants already tried, ignoring case and repeated spaces. |
| `round_index`, `attempts`, `postings` | Rounds are zero-based. Each attempt records the query, received count, added count and optional error. A dictionary stores records by ID. |
| `status`, `notes` | Record the outcome and relevant stop or failure details. |
| `batches`, `metrics`, `brief` | Reserved for later stages. The batch map stays empty. Metrics and brief remain null. |

## Verification

The Python 3.12 test run passed **74 tests**. The 47 CSV cases cover six clarification decisions, five plan reviews and 36 combinations of search state. One additional test checks the matrix itself. The remaining 26 tests cover workflow behaviour. The 201-record case verifies preservation for future batching. No batch analysis runs yet.

From the project root with the development environment active, run these checks.

```shell
python -m pytest -q
python -m pytest -q tests/test_routing_cases.py::test_routing_case
python -m mypy scout
python -m ruff check scout tests
python -m ruff format --check scout tests
```

To inspect one transition, run `python -m pytest -v "tests/test_routing_cases.py::test_routing_case[S38]"`. The test reads the third successor of `fetch` from the stream. Comparing only the final status would miss an unnecessary extra search.

## Design trade-offs and next review

- The small fixture parser recognises a few explicit ambiguity examples. It cannot interpret general hiring language yet.
- The fixtures assume each supplied ID is relevant. Matching, live provider errors, pay parsing and evidence links need real postings.
- The active plan selects the first unused fixture query. The later model-bound jobs tool must respect the same scope and search limits.
- Each invocation starts with empty state. To add real interaction, Sprint 2 will put the pause in a dedicated node, save the thread, validate resumed answers and test cancellation and repeated submissions.

**Review checkpoint** · Confirm the two-reply limit and the optional plan review, which defaults to off. Sprint 2 starts after approval.
