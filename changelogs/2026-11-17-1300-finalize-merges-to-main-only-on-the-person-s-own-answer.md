---
title: "Finalize merges to main only on the person's own answer, and only reports a pause that was actually recorded"
date: "2026-11-17"
time: "13:00"
type: manual
components:
  - build_orchestration
  - ac_driven_dev
summary: "finalize-feature.js's step-4 merge-to-main gate now settles only on a resume answer whose channel is \"person\" for that gate, and a pause is reported only after its record is read back from the pause store."
description: "The step-4 merge gate no longer dispatches a live status-checker agent to ask the user, so no agent reply can reach its settle path. resolveGate takes a personOnly option: an answer settles the gate only when its gate_id is this gate's and its channel is exactly \"person\". Any other answer, including one with no channel, is treated as no answer, logged as a WARNING and returned in the pause result as rejected_answer, naming what arrived and the gate it was expected for. The read-pause-record and pause-persist dispatches now go to shell-runner through shellStepDispatch (ADR-070) instead of status-checker, and a declined, result-less or non-zero read counts as no record. At the merge gate a pause write is confirmed by reading the record back for that gate; a failed, refused or unconfirmed write returns a distinct pause_persist_failed outcome naming the gate, and the run does not merge. A person's decline still halts at step 4 with reason user_declined_merge. The step-3.5 closure gate's pause write also moves to shell-runner, but it is not read back, so that gate still reports paused_awaiting_input. Fixes KI-BO-20260925-finalize-gate-accepts-agent-answers (BO-3200c-2-i)."
breaking: false
---

## Entry
