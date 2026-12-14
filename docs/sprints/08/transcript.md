# Talent Market Scout walkthrough

[Download the walkthrough (MP4, 2:23)](https://github.com/harshit234/talent-market-scout/raw/refs/heads/main/docs/sprints/08/walkthrough.mp4) · [Open the one-page write-up](write-up.pdf)

Harshit Gautam narrates this walkthrough. The text follows the edited English captions. The dashboard uses synthetic listings, and the [London and Austin samples](../../../samples/README.md) come from live searches. Follow along in the [source code](../../../scout).

## 00:00 · Talent Market Scout

Hi, I’m Harshit. I built Talent Market Scout to help recruiters answer questions like this.

## 00:08 · London · Comparing salaries

What should we pay a data analyst in London? I found 50 ads, but only five had comparable pay. Their median was £60,000.

## 00:19 · LangGraph · Keeping the evidence

The catch? Those five include trainees and senior analysts. I keep the ads in LangGraph so you can check.

## 00:28 · Two decisions that guide the search

I designed the workflow around two questions. Is the request clear? Do we have enough evidence?

## 00:35 · Offline demo · An ambiguous request

Here’s the offline demo. “Engineer, Texas” could mean a civil engineer in Dallas or a data engineer in Austin.

## 00:44 · Pausing before search

Instead of guessing, the agent asks me. This line pauses the workflow, and SQLite saves my progress.

## 00:53 · Clarifying the role and location

Even after I refresh, both questions are still here. I’ll choose Data Engineer in Austin, Texas.

## 01:01 · Checking the reply before resuming

The code checks which question I’m answering. An old browser tab can’t accidentally approve a new plan.

## 01:10 · Editing the search plan

I’ll ask for seven ads from the last seven days. See how the wider search disappears.

## 01:17 · Gemini and the Adzuna search tool

For a live search, Gemini chooses from the approved options. Python checks that choice before the LangChain tool calls Adzuna.

## 01:27 · Limits on widening the search

If we’re short on ads, the graph can widen the search twice.

## 01:33 · Austin · Why the brief is partial

In the live Austin run, I got 17 matches, then three more. That’s 20 against a target of 30. So the brief says “partial.”

## 01:45 · Counting skills once per ad

I process the ads in small batches. Even if a job mentions SQL five times, I count it only once.

## 01:54 · Inspecting the supporting ads

Back in the demo, I can click a skill and read the exact words from each ad that support it.

## 02:02 · Checking the report before export

Before I export, Pydantic checks the finding against those records. If a salary figure doesn’t match, the app holds back the report.

## 02:13 · Exporting the brief and interpreting the outlook

I can export the brief and its evidence. The hiring outlook reflects employer activity. It can’t predict time to hire.
