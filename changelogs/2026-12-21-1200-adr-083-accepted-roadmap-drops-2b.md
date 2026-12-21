---
title: "Architecture: ADR-083 accepted as built; roadmap drops ticket demotion and adds the LangGraph migration"
date: "2026-12-21"
time: "12:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
  - ac_driven_dev
summary: "The standalone agent runner's decision record now matches the runner that was built, and the roadmap follows the LangGraph plan: the ticket-thinning phase is dropped, and a phase for moving every route onto LangGraph is added. Documentation only; no behaviour change."
description: "ADR-083 Proposed -> Accepted, with §1 and §8 amended to the built runner (shared contract types, its own executor, admission and read budget); §4 and §6 marked planned. roadmap.json: phase_acbuild_2b_ticket_demotion removed, phase_langgraph_migration added (ADR-086 tiers 1-4), phase_acbuild_3_migration rewritten. ADR-026, ADR-084 and ADR-086 updated to match."
commits:
breaking: false
---

## Entry

**ADR-083 (standalone agent runner) is accepted as built.** The runner was built before the ADR
was accepted, and two rules did not match it. §1 required running through the kernel's
`CapabilityExecutor.ainvoke` seam, and §8 required the kernel's `Admission` and `BudgetPort`. The
runner shares the kernel's contract types, but it has its own provider dispatch, its own admission
checks and its own read budget, because the seam imports kernel packages that do not ship to
adopters. The ADR now says that. Context preparation (§4) and the eval harness (§6) are marked
planned. The Status table lists what exists and what is planned.

**Roadmap.**

- `phase_acbuild_2b_ticket_demotion` is removed. ADR-086 builds from acceptance criteria with no
  ticket, so there is nothing left to thin.
- `phase_langgraph_migration` is new. Its exit criteria are ADR-086 tiers 1-4, the shared
  interaction core, Atlas on 127.0.0.1, and how paused JS runs are handled.
- `phase_acbuild_3_migration` now covers moving consumers onto the graph runtime and retiring the
  ticket build routes.

**Other ADRs.**

- ADR-026's phase list records the drop and the rewrite.
- ADR-084 no longer calls ADR-083 Proposed.
- ADR-086 records #1509 as merged, and its open questions 3 (roadmap) and 5 (BA adapter) are
  resolved.

Twenty ACs (ACD-1600a\*, ACD-1800c\*, ACD-1900c-6, ACD-1900g\*) still name the removed phase in
`roadmap_phase`. They are not changed here.
