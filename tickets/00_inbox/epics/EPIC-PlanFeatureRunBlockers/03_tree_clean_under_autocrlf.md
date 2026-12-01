---
title: "ensure judges tree_clean by content under core.autocrlf=true, so a build that rewrites identical bytes is not dirty"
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
  - autocrlf
  - consumer-install
files_touched:
  - templates/scripts/worktree_readiness.py
  - unit_tests/build_orchestration/test_worktree_tree_clean_autocrlf.py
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

# 03: ensure judges tree_clean by content under core.autocrlf=true, so a build that rewrites identical bytes is not dirty

## Actor / Goal
In order to get a workspace from the maker on a machine with `core.autocrlf=true` (the WSL default in
DIAGraph), we need `ensure` to decide "clean" with the same notion of "changed" it uses to restore the
build's changes, so that a build which rewrites tracked files with content identical to HEAD no longer
ends in `VERIFY_FAILED: tree_clean`.

## Context
Source: [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md), item 3.
Line numbers verified against `origin/main` `19c9dc77` (`templates/scripts/worktree_readiness.py`).

- `:94-99` `tracked_changes` lists what the build changed with `git diff --name-only -z HEAD`, and
  `:128-143` `restore_build_changes` restores only those paths.
- `:102-112` `tree_is_clean` decides with `git status --porcelain -z --untracked-files=no`.
- `prove_ready` (`:324-369`) calls `restore_build_changes` at `:338` and refuses `tree_clean` at
  `:351-354`; `worktree.py:132` `with_restored_tree` re-reads it after the set-aside is put back.
- Mechanism (reproduced 2026-11-30 on one file): the index holds LF blobs (`i/lf w/crlf`); checkout with
  `autocrlf=true` writes CRLF and records the CRLF size in the index; the build rewrites the file with
  the package's LF bytes. `git diff` compares normalised content and lists nothing, so the file is never
  restored; `git status` sees the size change without re-hashing and reports it modified. DIAGraph saw
  about 500-850 such files. `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.autocrlf GIT_CONFIG_VALUE_0=false`
  made the same run pass.
- Constraint from this file's DECISION HISTORY (2026-10-23, EPIC-WorkspaceMakerHardening/07):
  `tree_is_clean` deliberately uses `git status`, not `git diff HEAD`, because diff's auto-refresh
  rewrote `.git/index` and made `verify` not read-only (BO-4300c-1). That must stay true.

## Design decision
On the **ensure path only**, refresh the index's stat data after the build's changes are restored and
before cleanliness is judged: `git update-index -q --refresh` in `prove_ready` right after
`restore_build_changes` (`:338`). Files whose normalised content equals the index become clean; files
the build really changed stay modified and are still refused. `tree_is_clean` itself and every
`verify` / `locate` / `list` path stay read-only and unchanged.

## Acceptance Criteria
- [ ] AC-1: Under `core.autocrlf=true`, when the install build rewrites a tracked file with bytes whose
      normalised content equals HEAD, `ensure` answers `ok` with `checks.tree_clean` true.
- [ ] AC-2: Under `core.autocrlf=true`, when the build changes a tracked file's content and it cannot be
      restored, `ensure` still refuses (no false clean).
- [ ] AC-3: `verify` on such a workspace leaves `.git/index` byte-identical.

## AC Coverage

| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |
| AC-3 | | | |

## Test Requirements

Run the DEPLOYED maker with the shared fixtures, used as they are (`deployed_maker_path()`,
`run_maker`, `make_project` from `unit_tests/build_orchestration/_workspace_maker_fixtures.py` /
`_workspace_maker_builders.py`). The project commits an LF text file; `core.autocrlf=true` reaches
every git the maker runs through `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.autocrlf
GIT_CONFIG_VALUE_0=true` in the maker's environment (the fixtures isolate global git config, so a
global setting would not arrive). The project declares a `workspace_install_command` whose script
rewrites that tracked file with its LF bytes. Before asserting, each test checks its own precondition:
in the new workspace `git status --porcelain` lists the file while `git diff --name-only HEAD` does
not. On `19c9dc77`, test 1 must be red with a `tree_clean` refusal.

```yaml
tests:
- name: test_build_rewriting_identical_lf_bytes_is_clean_under_autocrlf
  file: unit_tests/build_orchestration/test_worktree_tree_clean_autocrlf.py
  covers: [AC-1]
  asserts: ensure --kind feature answers status ok and checks.tree_clean true, after the precondition (status lists the file, diff does not) was observed in the workspace.
  framework: unittest
  type: integration
  angle: failure
- name: test_real_content_change_is_still_refused_under_autocrlf
  file: unit_tests/build_orchestration/test_worktree_tree_clean_autocrlf.py
  covers: [AC-2]
  asserts: With a build script that changes the tracked file's content and makes it unrestorable (e.g. read-only after the write), ensure does not answer ok and names tree_clean or BOOTSTRAP_DIRTIED_TRACKED.
  framework: unittest
  type: integration
  angle: discrimination
- name: test_verify_does_not_rewrite_index_under_autocrlf
  file: unit_tests/build_orchestration/test_worktree_tree_clean_autocrlf.py
  covers: [AC-3]
  asserts: After touching the tracked file's stat data in an ok workspace, verify leaves .git/index's bytes and mtime unchanged.
  framework: unittest
  type: integration
  angle: boundary
```

## Implementation Tasks
- [ ] Add the index refresh to `prove_ready` after `restore_build_changes`; log, do not refuse, if the refresh itself fails (the clean check that follows still decides).
- [ ] DECISION HISTORY entry naming why the refresh lives on the ensure path only.
- [ ] Make the red tests green; run the `unit_tests/build_orchestration/test_bo_4300*` family.

## Risk & Safety
- Touches money? No.
- Touches data? Writes `.git/index` stat data in a workspace the maker just made (ensure path only).
- `worktree_readiness.py` is 420 lines, over the file-size limit; keep the change to a few lines.
- Reversible: revert the commit.

## Comments

_(Append-only log -- leave blank when authoring.)_

### 2026-12-01 -- root cause fixed at the clone instead (branch fix/worktree-maker-pin-line-endings)

The same failure reappeared on 2026-12-01 (`ensure --kind ac --slug unified-breadcrumbs`, DIAGraph,
`core.autocrlf=true` in `~/.gitconfig`). It was fixed one step earlier than this ticket's design:
`templates/scripts/worktree_ensure_steps.py` `clone_main_checkout` now clones with
`-c core.autocrlf=input`, so the workspace's own config pins line endings before anything is checked
out. The checkout then holds the hub's LF bytes, the build's LF output does not change any file's size,
and `git status` and `git diff` agree again. `worktree_readiness.py` is untouched (no index write on any
path). Recorded as AC `BO-4300c-1-iv`, proven by
`unit_tests/build_orchestration/test_bo_4300c_1_iv.py` with the setting in an isolated global config
(`GIT_CONFIG_GLOBAL`), which is where the reported setting lives.

Left for whoever picks this ticket up: a setting passed at command scope (`git -c`, or
`GIT_CONFIG_COUNT` as this ticket's Test Requirements use) outranks any repository config by git's
design, so this ticket's AC-1 test as written would still go red. Decide whether command-scope
overrides need covering at all; if so, the index refresh designed above is still the way to do it.
