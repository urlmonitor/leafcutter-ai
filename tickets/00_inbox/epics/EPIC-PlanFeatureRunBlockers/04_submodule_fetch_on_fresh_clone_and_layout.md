---
title: "ensure fetches the package submodule whatever state the main checkout is in, and reports a submodule adopter as consumer"
status: todo
components:
  - worktree_manager
created: '2026-11-30'
last_updated: '2026-11-30'
depends_on: []
priority: medium
roadmap_phase: phase_1
advances_current_outcome: true
change_target: code
risk_surface: internal
complexity: low
requires_adr: false
requires_diagram: false
tags:
  - workspace-maker
  - submodule
  - consumer-install
files_touched:
  - templates/scripts/worktree_install.py
  - templates/scripts/worktree_layout.py
  - docs/reference/workspace-maker-answer.md
  - unit_tests/build_orchestration/test_worktree_submodule_fresh_clone.py
agents:
  architect-review: not_needed
  test-writer: needed
  python-coder: needed
  sql-coder: not_needed
  frontend-coder: not_needed
  llm-expert: not_needed
  test-runner: not_needed
  documentation-expert: not_needed
  pr-reviewer: needed
  ac-validator: not_needed
  ac-fulfillment-gate: not_needed
  commit: needed
  pull-request: not_needed
---

# 04: ensure fetches the package submodule whatever state the main checkout is in, and reports a submodule adopter as consumer

## Actor / Goal
In order to get a workspace from a fresh clone of an adopter that keeps the package in a git submodule,
we need `ensure` to fetch that submodule into the workspace even when the main checkout never ran
`git submodule update --init`, so that the install builds instead of failing with
`BOOTSTRAP_FAILED: scripts/build.py is absent`; and the answer should say `layout: "consumer"` for such
an adopter.

## Context
Source: [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md), item 4.
Line numbers verified against `origin/main` `19c9dc77`.

- `templates/scripts/worktree_install.py:73-94` `init_package_submodule`; the gate at `:87`:
  `if project_root is None or is_package(workspace / rel) or not (project_root / rel / _BUILD).is_file(): continue`.
  With the main checkout's `leafcutter/` empty, the fetch is skipped. The 2026-11-24 DECISION HISTORY
  entry (`:175-179`) relaxed the gate from the full signature to `scripts/build.py`, but it still
  depends on the main checkout's copy.
- `:157-162`: with no package folder and no `workspace_install_command`, `install_command` raises
  `scripts/build.py is absent: ...`; `worktree_readiness.py:67-71` maps it to `BOOTSTRAP_FAILED`. With a
  declared command (DIAGraph's `scripts/rebuild_leafcutter.py`) it fails later on the same missing
  `leafcutter/scripts/build.py`.
- `templates/scripts/worktree_layout.py:189-196` `layout_for` returns `consumer` only when the repo's
  parent directory is a different git repo, so a submodule adopter such as DIAGraph is always reported
  `dev`. Callers: `worktree.py:72`, `worktree_admin.py:145/:203/:227`. ADR amendment A1.9 says the
  field is informational and does not change where workspaces land.
- The submodule URL in the workspace's `.gitmodules` is resolved by git against the workspace clone,
  so the fetch does not need the main checkout's copy.

## Design decision
- `init_package_submodule` drops the main-checkout condition: it fetches each submodule the
  workspace's `.gitmodules` declares whose workspace copy is not yet the package, in declaration order,
  and stops as soon as `package_dir(workspace)` finds the package. A failed fetch of a submodule is
  raised only when no package was found afterwards; otherwise it is logged and the build goes on.
  `project_root` stays in the signature for callers.
- `layout_for` reports `dev` when the project root is itself the package (`worktree_install.is_package`,
  the self-hosting checkout) and `consumer` otherwise. Update the `layout` row of
  `docs/reference/workspace-maker-answer.md:49` to say so in one sentence.

## Acceptance Criteria
- [ ] AC-1: From an adopter main checkout whose package submodule was never initialised, `ensure`
      answers `ok` and the workspace holds the package's `scripts/build.py`.
- [ ] AC-2: An uninitialised submodule that is not the package does not make `ensure` refuse when the
      package is found (as a sub-folder or another submodule).
- [ ] AC-3: `layout` is `consumer` for the submodule adopter and `dev` for the self-hosting package checkout.
- [ ] AC-4: The existing `test_bo_4300b_2_iii.py` and `test_bo_4300b_2_iv.py` suites stay green.

## AC Coverage

| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |
| AC-3 | | | |
| AC-4 | | | |

## Test Requirements

Use `make_adopter` / `make_self_host` / `ensure` from
`unit_tests/build_orchestration/_bo_4300b_2_adopter_fixtures.py` as they are (they run the DEPLOYED
maker with local-path submodules allowed). For the fresh-clone case, after `make_adopter(package="submodule")`
run `git submodule deinit -f --all` in the project and assert, as the test's own precondition, that
`<project>/leafcutter/scripts/build.py` is absent. On `19c9dc77`, test 1 must be red with
`BOOTSTRAP_FAILED` and "scripts/build.py is absent", and test 3 red with `layout: dev`.

```yaml
tests:
- name: test_ensure_fetches_package_submodule_main_checkout_never_initialised
  file: unit_tests/build_orchestration/test_worktree_submodule_fresh_clone.py
  covers: [AC-1]
  asserts: ensure answers status ok and <workspace>/leafcutter/scripts/build.py exists, with the main checkout's leafcutter/ still empty afterwards.
  framework: unittest
  type: integration
  angle: failure
- name: test_unrelated_uninitialised_submodule_does_not_refuse
  file: unit_tests/build_orchestration/test_worktree_submodule_fresh_clone.py
  covers: [AC-2]
  asserts: With package="folder" plus a second, unrelated submodule whose hub URL no longer exists, ensure answers status ok.
  framework: unittest
  type: integration
  angle: boundary
- name: test_layout_reports_consumer_for_submodule_adopter_and_dev_for_self_host
  file: unit_tests/build_orchestration/test_worktree_submodule_fresh_clone.py
  covers: [AC-3]
  asserts: The ensure answer's layout is consumer for make_adopter(package="submodule") and dev for make_self_host.
  framework: unittest
  type: integration
  angle: discrimination
```

## Implementation Tasks
- [ ] Rewrite the fetch gate in `init_package_submodule`; DECISION HISTORY entry.
- [ ] Change `layout_for` to the package test; DECISION HISTORY entry; one-line doc row update.
- [ ] Make the red tests green; run the `unit_tests/build_orchestration/test_bo_4300*` family.

## Risk & Safety
- Touches money? No.
- Touches data? Fetches a submodule into a workspace the maker just created; never touches the main checkout.
- A fetch may now reach the network on a fresh clone where it was skipped before. That is the requested behaviour.
- Reversible: revert the commit.

## Comments

_(Append-only log -- leave blank when authoring.)_
