---
title: "An agent session can pass your answer on to a waiting run"
date: "2026-12-30"
time: "11:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Without a terminal at hand, a person can decide in the chat; the session passes the answer on, recorded as passed on."
description: "New command leafcutter relay and the channel relayed (DK-900f-1-v, ADR-085 Amendment 3). answer and submit are unchanged."
breaking: false
---

## Entry

`leafcutter relay` lets a Claude Code or Codex session pass a person's answer on to a waiting planning or build run. It takes one question, the answer, the person's own words and when they were said. The run goes on as after an answer at the terminal.

- The answer is recorded under its own channel, `relayed`, with the words and the kind of session. `list`, `status` and `result` show it under `relayed_answers`.
- Without the words it is refused. The gate's `cancel`, cancelling a run and decision runs are not passed on.
- A merge needs words said after the merge question was asked. Earlier words count for every other answer.
- Characters outside ASCII are sent as JSON escapes; damaged text is refused.
- It is a record, not a proof: a dishonest agent could invent the words.
- An older install that shares the run folder lists a run with such an answer as unreadable.
