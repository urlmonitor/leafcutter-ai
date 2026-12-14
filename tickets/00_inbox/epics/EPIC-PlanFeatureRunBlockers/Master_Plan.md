---
title: "EPIC: Fix the defects that blocked a /plan-feature run in a consumer install"
type: epic
epic_name: EPIC-PlanFeatureRunBlockers
created: '2026-11-30'
last_updated: '2026-11-30'
status: todo
components:
  - ac_store
  - commit_guardian
  - ac_driven_dev
  - worktree_manager
depends_on: []
change_target: code
risk_surface: internal
requires_adr: false
requires_diagram: false
roadmap_phase: phase_1
advances_current_outcome: true
tags:
  - plan-feature
  - ac-store
  - workspace-maker
  - consumer-install
---
# EPIC-PlanFeatureRunBlockers

## Goal

Fix, in the package, the five defects that stopped a `/plan-feature` run in the DIAGraph consumer
install on 2026-11-26, so that DIAGraph can drop its workarounds at the next pin bump. The source is the
bug report [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md),
kept in this folder; its line numbers were verified against `origin/main` `19c9dc77`. That file is not a
build ticket (no `NN_` prefix, no `agents:` map) and is closed when the five sub-tickets are done.

There are no AC-store records for these defects. Each sub-ticket's `## Acceptance Criteria` and
`## Test Requirements` are its contract, and no sub-ticket carries `source_ac`, so the red-baseline gate
reports "not applicable" and ac-validator / ac-fulfillment-gate are `not_needed`.

Build mode: `/build-feature` drives this epic. Every sub-ticket runs test-writer (failing tests that
reproduce the bug first), then python-coder, then pr-reviewer, then commit. The single epic PR is opened
by finalize-feature.

## Tickets

| # | File | Title | Source item | Depends On | Status |
|---|------|-------|-------------|------------|--------|
| 01 | [01_ac_schema_package_base_consumer_overlay.md](./01_ac_schema_package_base_consumer_overlay.md) | The AC schema a consumer enforces always carries every field the package agents write | 1 | -- | `[ ]` |
| 02 | [02_plan_feature_pause_store_runs_on_shell_runner.md](./02_plan_feature_pause_store_runs_on_shell_runner.md) | /plan-feature can pause at an unanswered gate: every pause-store step is one command that shell-runner runs | 2 | -- | `[ ]` |
| 03 | [03_tree_clean_under_autocrlf.md](./03_tree_clean_under_autocrlf.md) | ensure judges tree_clean by content under core.autocrlf=true | 3 | -- | `[ ]` |
| 04 | [04_submodule_fetch_on_fresh_clone_and_layout.md](./04_submodule_fetch_on_fresh_clone_and_layout.md) | ensure fetches the package submodule whatever state the main checkout is in, and reports consumer | 4 | -- | `[ ]` |
| 05 | [05_remove_deletes_directory_symlink_as_link.md](./05_remove_deletes_directory_symlink_as_link.md) | Workspace removal deletes a directory symlink as a link and names the real error | 5 | -- | `[ ]` |

## Dependencies and parallelism

No sub-ticket depends on another: each fixes a separate defect in separate files. The
five `files_touched` lists are disjoint, so the planner may run all five in one batch.

| File | Owner |
|------|-------|
| scripts/ac_store/_ac_schema_merge.py (new), scripts/ac_store/validate_ac_schema.py, templates/scripts/commit_guardian/_ac_schema_loader.py, scripts/build_phases_ac_store.py | 01 |
| templates/workflows-js/plan-feature.js, unit_tests/workflows/test_bo_2300a_1_ii.py, unit_tests/workflows/test_acd_2100a_4.py | 02 |
| templates/scripts/worktree_readiness.py | 03 |
| templates/scripts/worktree_install.py, templates/scripts/worktree_layout.py, docs/reference/workspace-maker-answer.md | 04 |
| templates/scripts/worktree_remove_checks.py, templates/scripts/worktree_remove.py | 05 |

Shared and read-only for everyone: `unit_tests/build_orchestration/_workspace_maker_fixtures.py`,
`_workspace_maker_builders.py`, `_bo_4300b_2_adopter_fixtures.py`, `unit_tests/_workflow_engine_harness.py`
and `unit_tests/_plan_feature_e2_runner.py`. A ticket that finds it needs another ticket's file stops
and reports it; it does not make the edit.

## Out of scope

- DIAGraph-side workarounds and the pin bump (done in DIAGraph after these land).
- Moving plan-feature's stage-end script steps to shell-runner (02 moves only the pause store).
- A build-time check that every field an agent template writes is in the enforced AC schema (01's Out of Scope).
