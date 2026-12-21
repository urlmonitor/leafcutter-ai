---
title: "Ten phantom-done acceptance criteria corrected, and the missing owner for workflow-JS bodies recorded"
date: "2026-12-14"
time: "16:00"
type: manual
components:
  - build_orchestration
  - agent_registry
summary: "Ten build-orchestration acceptance criteria said done while a child they depend on was still todo or not_started on main. Each is corrected to the status its children support: todo when no child is done, in_progress when some are. A new known issue, KI-AR-006, records that no agent is chartered to edit templates/workflows-js/ bodies even though open ACs assign that work to llm-expert. Both parts are salvaged from the closed PR #968, re-checked against current main; #968's code is not carried over."
description: "docs/acceptance-criteria/build-orchestration: BO-1100d-1, BO-1900d-1, BO-2500c-1, BO-2900d-1, BO-530-1, BO-560-1, BO-560-3 (done -> todo); BO-2200b-3, BO-2300a, BO-2300 (done -> in_progress), each with an amended_by reason naming the open child. docs/known-issues/agent-registry/open-high-ki-ar-006.md and the agent-registry.md index row."
commits:
breaking: false
---

## Entry

Ten acceptance criteria in build-orchestration no longer report work as finished when part of
it is still open. Each one was done on paper while at least one of its child criteria was
still todo, so status reports and anything that trusts the store counted unfinished work as
shipped. Each now shows `todo` or `in_progress`, whichever its children support, and records
which child is open.

A new known issue, KI-AR-006, records that no agent's charter covers editing the workflow
bodies under `templates/workflows-js/`. Open criteria that change those files name
`llm-expert`, which declines the work. The entry lists the 24 open records affected and the
two-part fix direction.
