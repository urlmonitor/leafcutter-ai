---
title: Draft, lint and correct criteria once in a bounded loop on the generic graph, publishing only a validated batch
date: "2026-12-23"
time: "12:00"
type: manual
components: 
  - decision_kernel
  - build_pipeline
summary: "Fast-lane delivery of 'Draft, lint and correct criteria once in a bounded loop on the generic graph, publishing only a validated batch'."
description: "Fast-lane build of DK-700f-5 (branch fastlane/dk-700f-5). Built acceptance criteria: DK-700f-5, DK-700f-5-i, DK-700f-5-ii, DK-700f-5-iii, DK-700f-5-iv. Files added: kernel/standalone_agent/ba_lint/__init__.py, kernel/standalone_agent/ba_lint/ac_lint.py, kernel/standalone_agent/ba_lint/ac_snapshot.py, kernel/standalone_agent/ba_lint/ba_lint_loop.py. Files modified: kernel/standalone_agent/ba/claude.py, kernel/standalone_agent/graph/factory.py, kernel/standalone_agent/graph/hooks.py, kernel/standalone_agent/output.py, scripts/build_phases_standalone_agent.py."
breaking: false
---

## Entry

The business-analyst graph now lints a drafted batch of criteria in an isolated snapshot of the store with the same seven checks the commit hooks run. Only author-fixable failures (title and criteria) trigger the one allowed correction call; renderer-owned field errors, scope breaches, an empty diff, unsound checker results and a spent budget stop the run without publishing. A batch is recorded as accepted only after validation, so a rejected publication is never replayed by a later run.
