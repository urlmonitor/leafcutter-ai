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
  test-writer: needed
  python-coder: needed
  test-runner: needed
  pr-reviewer: needed
  commit: needed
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
- [ ] test-writer
- [ ] python-coder
- [ ] test-runner
- [ ] pr-reviewer
- [ ] commit

## Comments

_(Append-only log -- leave blank when authoring.)_
