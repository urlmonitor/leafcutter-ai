---
title: "leafcutter answer takes a person's answer and cancels a waiting run"
date: "2026-12-25"
time: "23:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "New commands leafcutter answer, submit and cancel; only a person channel with a proof can answer or cancel a waiting run."
description: "DK-900f-1, DK-900f-1-i to -iv. New kernel.graphs.answering, kernel.interaction.channel_proof and os_user. Route gains load_answer; CancelInfo gains an optional channel."
breaking: false
---

## Entry

`leafcutter answer` lists the questions waiting for a person and takes the answer, or a confirmed cancel, at an interactive terminal. `leafcutter submit` and `leafcutter cancel` are the way in for Atlas and need a proof made with the per-user key. An agent session, piped input or a forged channel is refused and takes no answer slot.

An accepted answer continues the same run in its own process. `plan-feature` and `build-feature` cannot take an answer until their graphs ship (`route_unavailable`). Decision runs are listed but not answerable here yet; `status` names no answer command for them. A run that is running cannot be cancelled yet.

This stops mistakes and honest agents, not a hostile program running under the same account (ADR-085 section 3.7). See `docs/how-to/answer-or-cancel-a-waiting-run.md`.
