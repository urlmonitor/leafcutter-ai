---
title: A planning author whose files are refused is told why and asked once more
date: "2026-12-30"
time: "03:00"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: "A planning run asks an author once more, with the reasons, when the check refuses what its files hold."
description: "DK-900b-2-vii. When the check of a planning step refuses proposed product truth or requirement records for what they hold, the same step is asked once more with the same model and allowance and is told the reason; the product owner is told the reasons found in all records together, except that a record of the wrong shape is not also asked about its parent and a file that cannot be read as a record is refused alone. A second refusal stops the step, and refusals not about the content are not asked again, among them a store check that could not be completed. The reasons sent with the second call are shortened when they are long, and say so. Files modified: kernel/graphs/model_step.py, kernel/graphs/model_step_repeat.py (new), kernel/standalone_agent/errors.py, kernel/standalone_agent/families/planning/family.py, kernel/standalone_agent/families/planning/records.py, kernel/standalone_agent/families/planning/truth_checks.py, kernel/standalone_agent/families/planning/validators.py, scripts/build_phases_graph_runs.py, scripts/build_phases_standalone_agent.py, config/package_boundary.json, the DK-900b-2-vii record, tests/kernel/integration/planning_run/asked_again/."
breaking: false
---

## Entry

A planning author whose files the check refuses for what they hold is told why and asked once more, instead of ending the run at once.
