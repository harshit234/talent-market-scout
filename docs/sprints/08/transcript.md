# Talent Market Scout walkthrough

[Download the 2 minute 48 second recording](https://github.com/harshit234/talent-market-scout/raw/refs/heads/main/docs/sprints/08/walkthrough.mp4) · [Open the one-page write-up](write-up.pdf)

The recording uses synthetic narration and embedded captions. London and Austin are saved [live runs](../../../samples/README.md). The dashboard demonstration uses a local database and synthetic listings. The source excerpts come from the [Python package](../../../scout).

## 00:00 · The hiring decision

Could you defend a salary recommendation in a client meeting? Talent Market Scout lets you trace a number back to the jobs behind it.

## 00:08 · London · Live sample

In London, fifty ads matched. Thirty disclosed pay, but only five had comparable annual figures. The median was sixty thousand pounds. The trainee and senior titles explain why the range needs a second look.

## 00:20 · Typed state

The workflow runs as a LangGraph state machine. Each thread keeps the hiring request, the proposed plan, the search attempts and the evidence used in the brief.

## 00:30 · Conditional edges

Two decisions control the graph. Is the request clear? And do we have enough usable ads? Python sets the limits. The model can choose only within them.

## 00:40 · Austin · Offline demo

Here is the local dashboard with synthetic postings. Watch what happens when I enter Engineer, Texas. The agent needs a discipline and a city before it can search.

## 00:50 · Pause before search

The ask node calls interrupt. The graph saves its place in SQLite. The questions are already in state, so replaying the node makes no provider call.

## 00:59 · Clarify the request

Even after a reload, the questions are still here. I choose Data Engineer in Austin, Texas. The plan opens with zero searches.

## 01:08 · Resume safely

Resume checks the thread and the outstanding interrupt together. A stale reply cannot approve a different plan. The accepted reply continues the same conversation.

## 01:18 · Human review

I can change the plan before approval. Here I want seven days and seven postings. The wider fallback disappears. Approving runs the search within that shorter window.

## 01:28 · Live search

For a live request, LangChain binds one search tool to Gemini. The first query uses the requested title. Later choices are checked against unused options before calling Adzuna.

## 01:39 · Evidence threshold

After each search, the graph counts unique ads. A small sample can trigger up to two expansions. A provider failure takes a separate path and preserves any usable evidence.

## 01:50 · Austin · Live sample

Look at the real Austin run. The first window found seventeen ads. The wider window added just three. Thirteen repeats were removed. With twenty ads against a target of thirty, the brief is marked partial.

## 02:02 · Batch analysis

The graph splits long inputs by row count and byte size. Two workers can process batches in parallel. Python checks skill mentions against the text, then counts each skill once per posting.

## 02:14 · Check a finding

Back in the demo, clicking a skill opens its supporting postings. The evidence view shows the matching text and the source identifiers, so a reviewer can inspect the claim.

## 02:25 · Report validation

Before export, a Pydantic validator checks the claims against the source rows. Both downloads use that same verified report. A changed salary or unsupported finding fails validation.

## 02:36 · Hand off the brief

I can download Markdown for a client or JSON for an audit. The hiring outlook measures employer activity. Candidate availability and time to hire still need independent evidence.
