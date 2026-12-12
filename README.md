# Talent Market Scout

A planned LangGraph workflow for answering a hiring manager’s questions about job volume, pay, skills and competition using traceable job postings.

**Status** · Sprint 0 is ready for review. Implementation starts after design approval.

## Sprint 0 · Architecture

[Architecture and typed state](docs/sprints/00/Talent_Market_Scout_Sprint_0.pdf) · [47 routing cases](docs/sprints/00/Sprint_0_Routing_Cases.csv)

The model interprets requests and proposes job queries. Python validates each call, chooses the next step from typed state and calculates statistics. The same validated state and policy always lead to the same route.

```mermaid
flowchart TD
    A[Read request] --> B{Clear scope?}
    B -->|No| C{Replies left?}
    C -->|Yes| D[Pause for clarification]
    D -->|Resume same thread| A
    C -->|No| E[Return missing fields]
    B -->|Yes| F[Plan and validate query]
    F --> G[Fetch and deduplicate]
    G --> H{Evaluate evidence}
    H -->|Thin sample and expansion allowed| I[Broaden up to twice]
    I --> F
    H -->|Full or partial sample| J[Analyse batches and aggregate]
    H -->|No usable evidence| K[Explain empty result or failure]
    J --> L[Verify and render JSON and Markdown]
```

For example, “Engineer, Texas” should trigger questions about engineering discipline and geographic scope. “Data Analyst, Bangalore” should proceed directly. A failed API call must never count as evidence of low demand.

The CSV defines expected behaviour for six clarification cases, five plan decisions and 36 search scenarios. Runtime tests are planned for Sprint 1.

## Delivery plan

| Sprint | Review milestone | Status |
| --- | --- | --- |
| 0 | Architecture, state schema and routing decisions | In review |
| 1 | Compiled StateGraph, typed state and offline routing tests | Planned |
| 2 | Clarification, checkpointed resume and optional plan review | Planned |
| 3 | Model-bound jobs tool, relevance filtering, deduplication and bounded retries | Planned |
| 4 | Batch analysis, pay normalization, skill counts and demand metrics | Planned |
| 5 | Validated brief, evidence links, confidence labels and outlook | Planned |
| 6 | Web interface, human input and report downloads | Planned |
| 7 | Failure recovery, large samples and evidence checks | Planned |
| 8 | Setup guide, two sample runs, write-up and demo | Planned |

Each sprint ends with a review of changes, verification results, limitations and the next milestone.
