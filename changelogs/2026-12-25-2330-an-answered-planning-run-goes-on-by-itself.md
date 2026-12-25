---
title: "An answered planning run goes on by itself"
date: "2026-12-25"
time: "23:30"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A person answers a gate of a planning run with leafcutter answer, and the same run continues."
description: "DK-900d-2, DK-900f-1. New kernel.graphs.planning.answer (check, resume). Route gains restartable_answer; continue_planning_run applies a recorded gate answer."
breaking: false
---

## Entry

`leafcutter answer` and `leafcutter submit` now take the answer of a `plan-feature` gate. The same run continues in its own process: `approve` or `cancel` at a stage, `approve -- priority: high` (or another level) at the last one, `force` or `cancel` for a request triage found covered.

An answer the run cannot take is refused before it is recorded. A continuation that fails leaves the run restartable; a killed one leaves it running. `continue_planning_run` goes on from either, applies a recorded answer and puts a run that had reached its next gate back to waiting. If the command died before the run was set running, the identical answer sent again starts it. `build-feature` cannot take an answer yet.
