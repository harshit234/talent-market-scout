# Sprint 2 review · Human decisions and saved conversations

**Review outcome** · A clear request proceeds immediately by default. An ambiguous request waits for the missing details. An optional second pause lets the user approve, edit or cancel the plan before any job search.

[Setup and terminal walkthrough](../../../README.md#run-the-offline-demo) · [Recorded conversation](trace.json) · [Graph](../../../scout/graph.py) · [Session management](../../../scout/sessions.py)

## Follow one thread across four processes

The [recorded conversation](trace.json) contains four CLI responses from the same SQLite database. The thread and interrupt IDs have readable aliases. The questions, edits, queries, statuses and counts are the actual outputs from the offline run.

| Step | User input | Saved result | Searches so far |
| --- | --- | --- | ---: |
| 1 | Engineer, Texas | Two questions about role and location | 0 |
| 2 | Software Engineer | Role saved. Only the location question remains. | 0 |
| 3 | Austin, Texas | The proposed plan targets 50 IDs over 30 days, with a 60-day fallback. | 0 |
| 4 | Edit to 35 IDs and 14 days | The active plan uses one 14-day query. The fixture supplies 50 IDs. | 1 |

The target determines when to stop gathering. The workflow keeps every distinct returned ID. No live provider was called, and the counts do not measure hiring demand.

## How it resumes

```mermaid
sequenceDiagram
    participant U as Reviewer
    participant C as CLI
    participant G as LangGraph
    participant S as SQLite
    U->>C: Submit ambiguous request
    C->>G: Start a new thread
    G->>S: Save the questions and pause
    G-->>C: Return thread and interrupt IDs
    C-->>U: Ask for missing details
    U->>C: Reply later
    C->>S: Check the current interrupt
    alt Current and valid
        C->>G: Resume this interrupt
        G->>G: Validate scope again
        opt Review enabled and scope clear
            G->>S: Save the plan and pause
            G-->>U: Request a decision
            U->>C: Approve, edit or cancel
            C->>G: Resume the plan decision
        end
    else Stale or malformed
        C-->>U: Reject without changing the saved prompt
    end
```

The thread ID identifies the conversation. The interrupt ID identifies one pending decision within it. An answer to a previous question cannot approve a newer plan, even when the thread ID matches.

The graph prepares questions in `scope` and builds the search plan in `plan`. The separate `ask` and `review_plan` nodes call `interrupt()`. LangGraph re-enters the paused node on resume, so these nodes avoid external calls before the interrupt. A session supplies `Command(resume={interrupt_id: payload})` on the original thread. A new process can reopen the checkpoint with the same database and thread ID.

## Rules to review

- **Clarification.** Answer either or both outstanding fields. A partial answer preserves the resolved field. Two valid but vague submissions end in `needs_input`. Empty or malformed submissions leave the current prompt intact.
- **Optional review.** Set `--review` when starting a request. The saved policy persists after a restart. Approval uses the proposed plan. Cancellation ends the run before fetching.
- **Edits.** Editing also approves the changes. The target must be a positive integer. The lookback must be 1–60 days. A new lookback applies to all title variants and removes duplicate queries. The role and location remain fixed.
- **Replay protection.** The session acquires a local file lock, reads the current interrupt, validates the reply and invokes the graph before releasing the lock. Human thinking time holds no lock. A second submission sees the new checkpoint and is rejected.
- **Run history.** Each accepted reply retains its original questions, including partial answers. The final view includes the effective plan, review action, attempts and stop reason.

## Try the JSON interface

With the project environment active, run the following commands in a Bash shell. Replace `THREAD` and `PROMPT` with the values returned by the previous step. A new interrupt has a new ID. Windows users can use the [interactive PowerShell example](../../../README.md#windows-powershell) without quoting JSON.

```bash
python -m scout --request "Engineer, Texas" --review --json
python -m scout --resume THREAD --interrupt-id PROMPT --reply '{"role":"Software Engineer","location":"Austin, Texas"}' --json
python -m scout --show THREAD --json
python -m scout --resume THREAD --interrupt-id NEW_PROMPT --reply '{"action":"edit","target":35,"days":14}' --json
```

Use `{"action":"approve"}` or `{"action":"cancel"}` for the other decisions. A malformed or stale command exits with a nonzero status. Read the thread again to see the current prompt. The interactive terminal also accepts `:pause`, which saves your place and discards any text from the current unsubmitted form.

## Implementation and verification

| Code | What to inspect |
| --- | --- |
| [graph.py](../../../scout/graph.py) and [routing.py](../../../scout/routing.py) | Interrupt placement, optional review, bounded clarification and conditional edges |
| [state.py](../../../scout/state.py) and [human.py](../../../scout/human.py) | Typed question history, response validation, target and date edits |
| [sessions.py](../../../scout/sessions.py) | SQLite persistence, thread isolation and rejection of stale replies |
| [interactive.py](../../../scout/interactive.py) and [CLI entry point](../../../scout/__main__.py) | Terminal input, inspection, JSON submission and saved prompts |
| [Session tests](../../../tests/test_sessions.py) | 29 checks, including native interrupts, replay, validation, edits, reloads and two competing clients |
| [CLI tests](../../../tests/test_session_cli.py) | Three checks using separate processes for restart, duplicate submission and invalid edits |

**106 tests passed** on Python 3.12, including all 74 earlier tests and 32 new checks. The nine scripted Sprint 1 traces also matched their saved outputs. To repeat the checks, run these commands from the project root.

```shell
python -Werror -m pytest -q
python -m mypy scout
python -m ruff check scout tests
python -m ruff format --check scout tests
```

The first restart experiment exposed a conversion issue. Checkpoints returned lists where the typed plan and question history expected tuples. The two fields now accept the container conversion while each record retains strict validation. The restart tests read back nested fields and apply a real plan edit.

## Limits and next decision

- Use this as a single-machine demo. The default database is `.scout/checkpoints.sqlite`. It stores entered text locally and is excluded from Git. Anyone with access to that file can read the data. A thread ID alone provides no user authentication.
- The lock serialises operations on one database. Duplicate submissions are covered for cooperating local clients. Crash recovery during an external API call and distributed workers will need separate safeguards.
- The parser expects `role, location` and recognises a limited set of vague phrases. The jobs source still supplies synthetic IDs. There is no live market brief yet.

**Sprint 3 is pending review.** The next milestone is model-bound retrieval from a real jobs API, including relevance filtering, deduplication and bounded search expansion.
