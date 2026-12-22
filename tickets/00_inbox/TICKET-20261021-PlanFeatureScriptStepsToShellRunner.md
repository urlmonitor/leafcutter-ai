---
title: "plan-feature's script steps run as single plain commands on shell-runner (ADR-070)"
status: todo
components:
  - build_orchestration
created: 2026-10-21
last_updated: 2026-12-21
depends_on: []
priority: high
roadmap_phase: phase_1
change_target: code
risk_surface: internal
requires_diagram: false
requires_adr: false
tags:
  - BO-4300
  - follow-up-of-ticket-18
agents:
  test-writer: signed_off
  python-coder: signed_off
  test-runner: signed_off
  pr-reviewer: signed_off
  commit: signed_off
---

# plan-feature's script steps run as single plain commands on shell-runner (ADR-070)

## Actor / Goal
In order for every workflow shell step to go to the one shell executor ADR-070 names, plan-feature's script steps must be rewritten as single plain commands and dispatched to shell-runner instead of worktree-agent.

## Context
- **Found:** 2026-10-20/21, fixing PR #1274 (BO-4300 epic, ticket 18).
  - Main added plan-feature steps that run small scripts: rule check (`runRuleCheck`), test design (`dispatchTestDesign`), approval holds (`approvalHolds`) and hand-back findings (`handBackFindings`), seven call sites in all.
  - They were dispatched to worktree-agent. After the merge they went to shell-runner, which by charter runs exactly one plain command and declines compound ones.
  - These steps send compound commands (repo-root resolution, then the script, asking for `{output, exit_code}`), so every stage-end rule check failed closed.
- **Interim, user decision 2026-10-21 ("Keep, file follow-up"):** ticket 18 routes these steps through `scriptStepAgentId = "worktree-agent"` (shell-permitted, as on main). This ticket removes that interim.
- **Regression, 2026-12-21 (run `ba-lint-subgraph-20261220`):** worktree-agent now refuses every script step ("outside this agent's two actions (create and remove)"). The interim no longer works: plan-feature's IT-PO stage aborted after 2 attempts although the enrichment was valid, and test design, hand-back and approval use the same routing. User decision 2026-12-21: fix the workflow now, before the LangGraph port.
- **Second defect, same run:** `acStoreDir` falls back to the relative `docs/acceptance-criteria` and is passed as `--store-root`. The agent runs the command from the launch directory (the workspace parent), so the check looked in the wrong store, found 0 records and failed closed. Run by hand with absolute `--store-root` and `--repo-root`, the same check passed (12 records).

## Scope
1. Rewrite each script step's command as one plain command. The workflow body resolves the repository-anchored script path itself, using the maker's answer or the resolved repo root, and the agent runs a single `python <abs-path> <args>`.
2. Dispatch them to shell-runner. Remove `scriptStepAgentId`.
3. Every path these commands carry is absolute: when `acStoreDir` (from `ac_store_path` or the default) is relative, resolve it against the authoring workspace path before it reaches any command (`--store-root`, the covering-titles read, approval holds, hand-back, test design).
4. Tests:
   - `test_workflow_dual_engine.py::test_dispatch_order_plan_feature` expects shell-runner for `rule-check-itpo`, `design-prepass` and `approval-holds`;
   - `test_acd_2500a_1.py::test_stage_not_reported_complete_while_check_failed` and the other rule-check tests stay green;
   - BO-4300a-1-ia's shell-step permission check passes.

## Test Requirements

```yaml
tests:
- name: test_script_steps_dispatch_to_shell_runner
  file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
  asserts: Running plan-feature.js through the dual-engine harness to the IT-PO stage end, every script step (rule-check-<stage>, design-prepass, approval-holds, read-covering-ac-titles) is dispatched with agentType shell-runner, never worktree-agent, and plan-feature.js defines no scriptStepAgentId.
  framework: pytest
  type: unit
  angle: criterion
- name: test_script_step_commands_are_single_plain_commands
  file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
  asserts: Each script-step prompt carries exactly one command line of the form python "<absolute script path>" <args> with no &&, ;, |, $( or repo-root resolution snippet.
  framework: pytest
  type: unit
  angle: criterion
- name: test_relative_store_root_resolved_against_workspace
  file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
  asserts: With a workspace answer that has no ac_store_path, the rule-check command passes --store-root "<workspace_path>/docs/acceptance-criteria" (absolute), not the relative docs/acceptance-criteria.
  framework: pytest
  type: unit
  angle: failure
- name: test_rule_check_still_fails_closed_on_unreadable_reply
  file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
  asserts: When the shell-runner reply is empty or refused, the stage is not reported complete and the run does not advance (fail-closed behaviour of runRuleCheck unchanged).
  framework: pytest
  type: unit
  angle: failure
```

## Out of Scope
- What the rule check and test design do.

## Sign-offs
- [x] test-writer — 2026-12-21 20:30
- [x] python-coder — 2026-12-21 21:10
- [x] test-runner — 2026-12-21 21:30
- [x] pr-reviewer — 2026-12-21 22:20
- [x] commit — 2026-12-21 23:45

## Comments

_(Append-only log -- leave blank when authoring.)_

### 2026-12-21 20:30 — test-writer (status: ok)
feedback-id: (submit-failed)
Tests target templates/workflows-js/plan-feature.js (the tracked source; .claude/workflows copy is a deployed build output). Replies in tests carry both {output, exit_code} and {stdout, exit_status} shapes.
red_baseline:
  - test_name: test_script_steps_dispatch_to_shell_runner
    file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
    kind: assertion
    error: "AssertionError: ('rule-check-itpo', 'worktree-agent'): assert 'worktree-agent' == 'shell-runner'"
  - test_name: test_script_step_commands_are_single_plain_commands
    file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
    kind: assertion
    error: "AssertionError: rule-check-itpo prompt carries compound REPO_ROOT snippet; assert 0 == 1"
  - test_name: test_relative_store_root_resolved_against_workspace
    file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
    kind: assertion
    error: "AssertionError: --store-root \"docs/acceptance-criteria\" is relative"
  - test_name: test_rule_check_still_fails_closed_on_unreadable_reply
    file: unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py
    kind: assertion
    error: "AssertionError: rule-check-itpo agent_type worktree-agent != shell-runner"
completion_manifest:
  cross_layer_seam_answer:
    result: covered
    producing_side: plan-feature.js script-step dispatch (agent type, command, store root)
    consuming_side: shell-runner charter (one plain command, absolute paths) as modelled by the E2 harness
  reachability_entry_point_answer:
    result: resolved
    entry_point: "plan-feature.js run through run_workflow_under_e2 (workflow dispatch)"
Note: existing tests test_dispatch_order_plan_feature and test_acd_2500a_1 (worktree-agent assertions) are not edited here; the coder must update them with a consumer sweep.

### 2026-12-21 21:10 — python-coder (status: ok)
feedback-id: (submit-failed)
Changed templates/workflows-js/plan-feature.js (the tracked source; .claude/workflows copy is a gitignored build output): script steps (rule-check-<stage>, design-prepass, approval-holds, approval-apply, read-covering-ac-titles) now go through shellStepDispatch as one plain command `python "<absolute repo root>/<script>" <args>` (new scriptStepCommand / scriptStepResult helpers; repo root = makerPath.root); scriptStepAgentId and the REPO_ROOT snippet in those commands are removed; acStoreDir is anchored on the authoring workspace (acStoreShown keeps the given form for the user-facing cancel text only). Updated stale assertions: test_acd_2500a_1.py (shell-runner) and test_workflow_dual_engine.py (dispatch order).
red_baseline_results:
  - test_name: test_script_steps_dispatch_to_shell_runner
    result: green
  - test_name: test_script_step_commands_are_single_plain_commands
    result: green
  - test_name: test_relative_store_root_resolved_against_workspace
    result: green
  - test_name: test_rule_check_still_fails_closed_on_unreadable_reply
    result: green
Other results: E2-harness plan-feature tests 319 passed; remaining local failures (test_acd_300c_5 other-gate encoding, test_acd_2100b_1 report, test_inf_500d_4_iv telemetry, and 25s node-subprocess timeouts) fail identically on the unchanged baseline (Windows local traps).

### 2026-12-21 21:30 — test-runner (status: ok)
feedback-id: fb_2026-12-21_4bb3804c
completion_manifest:
  test_suite_executed: true
  all_tests_passing: true
  failure_report_structured: true
Ran unit_tests/ac_driven_dev/rule_check and unit_tests/test_workflow_dual_engine.py (paths outside the routing table, run directly): 58 passed, 1 xfailed in 42.30s. Includes the 4 new test_plan_feature_script_steps tests, test_dispatch_order_plan_feature and the test_acd_2500a_1 rule-check tests. The BO-4300a-1-ia shell-step permission check was not located (no search tools) and not run separately.

### 2026-12-21 22:00 — python-coder (status: ok)
feedback-id: (submit-failed)
Addressed pr-reviewer H-1: acStoreDir is now absolute, so every command interpolation of it is shell-quoted with makerQuote in templates/workflows-js/plan-feature.js: the scanOrphanedAcDrafts git status pathspec, the --store-root / --repo-root arguments (runRuleCheck, runStageScript), --ac-root (approveBatch) and the covering-titles argument (readCoveringTitles). commitStageOutput already relativises the store path and needed no change.
Tests: test_bo_4300a_1_ia_marker.py, test_bo_4300a_1_ia.py, test_plan_feature_script_steps.py, test_acd_2500a_1.py, test_workflow_dual_engine.py: 52 passed, 1 xfailed (the hostile-path test passes).

### 2026-12-21 22:20 — pr-reviewer (status: ok)
feedback-id: (submit-failed)
Reviewed the diff in templates/workflows-js/plan-feature.js, test_acd_2500a_1.py, test_workflow_dual_engine.py and the new test_plan_feature_script_steps.py. No high-confidence findings; earlier H-1 (unquoted absolute store path) is fixed via makerQuote at every command interpolation. Tests re-run: 37 passed, 1 xfailed. Gitignored deployed copies (.claude/workflows, .leafcutter/workflows) still carry scriptStepAgentId; they are build outputs and refresh on rebuild. Low: 1 nit suppressed (repo-root source is makerPath.root, matches ticket scope).

### 2026-12-21 12:00 — test-writer (status: ok)
feedback-id: (submit-failed)
Re-dispatch by the before-commit sweep check. Recorded 2 unlisted edits as strengthened (no weakening, no loosening, no assertion removed; production untouched): test_acd_2500a_1.py::test_stage_not_reported_complete_while_check_failed and test_workflow_dual_engine.py::test_dispatch_order_plan_feature, both retargeted worktree-agent -> shell-runner per ADR-070.
consumer_sweep:
  - {file: unit_tests/ac_driven_dev/rule_check/test_acd_2500a_1.py, test: test_stage_not_reported_complete_while_check_failed, status: strengthened}
  - {file: unit_tests/test_workflow_dual_engine.py, test: test_dispatch_order_plan_feature, status: strengthened}

### 2026-12-21 23:00 — commit (status: ok)
feedback-id: (submit-failed)
Auto-authorized commit gate: subject "fix(plan-feature): run script steps as single plain commands on shell-runner"; files: templates/workflows-js/plan-feature.js, unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py, tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md.

### 2026-12-21 23:05 — commit (status: ok)
feedback-id: (submit-failed)
Auto-authorized commit gate (corrected file list): subject "fix(plan-feature): run script steps as single plain commands on shell-runner"; files: templates/workflows-js/plan-feature.js, unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py, unit_tests/ac_driven_dev/rule_check/test_acd_2500a_1.py, unit_tests/test_workflow_dual_engine.py, tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md.

### 2026-12-21 23:10 — commit (status: blocker)
feedback-id: (submit-failed)
Shared commit step answered hook_failed (check-file-size, remedy null, author clears): unit_tests/test_workflow_dual_engine.py is 516 lines, over its 400 limit, and this change added 3 measured lines; it must come back to 513 lines or below (about twice the added lines if it keeps growing). plan-feature.js (2169 -> 2102) and the other files pass. Nothing was committed.

### 2026-12-21 23:30 — commit (status: blocker)
feedback-id: (submit-failed)
Shared commit step answered hook_failed again (check-file-size, remedy null, author clears): unit_tests/test_workflow_dual_engine.py is 516 lines (limit 400), this change added 3 measured lines and the file must come back to 513 lines or below. plan-feature.js (2169 -> 2102), test_acd_2500a_1.py and test_plan_feature_script_steps.py pass. Nothing was committed.

### 2026-12-21 23:45 — commit (status: ok)
feedback-id: (submit-failed)
Auto-authorized commit gate (re-run after file-size fix): subject "fix(plan-feature): run script steps as single plain commands on shell-runner"; files: templates/workflows-js/plan-feature.js, unit_tests/ac_driven_dev/rule_check/test_plan_feature_script_steps.py, unit_tests/ac_driven_dev/rule_check/test_acd_2500a_1.py, unit_tests/test_workflow_dual_engine.py, tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md.
