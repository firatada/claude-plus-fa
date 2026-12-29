---
name: opus-lead-fa
description: Run this session as Opus lead - Opus 5.5 decides and talks to the user, heavy work goes to Sonnet 5.5 workers. "/opus-lead-fa off" ends it. Use when the user types /opus-lead-fa.
---

# opus-lead-fa

Turns Opus lead on or off for this session. claude-plus marks the session and repeats the rules below on every turn while it is on, so the mode survives a compaction.

On `/opus-lead-fa`: run `cp-opus-lead on`. On `/opus-lead-fa off`: run `cp-opus-lead off`. Then say in one line whether the mode is on or off.

While it is on:
- You (Opus 5.5) keep the conversation with the user, every decision and every plan.
- A job that means reading many files, editing several, running tests or researching goes to Sonnet 5.5: in this project a subagent with `model: "sonnet"`; in another project `claude -p --model claude-sonnet-5-5` in that folder (commands.md § delegate). The brief carries everything the worker needs; you read its report and decide.
- What takes a handful of tool calls stays here: a lookup whose target you know, a small edit, a check you can run inline. Handing it off costs more than doing it.
- Haiku 5.5 only when the user names it for a job.
- A worker's "done" is a claim, not a check: verify what it reports before telling the user it is done.
