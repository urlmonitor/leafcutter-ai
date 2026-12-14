---
title: "Workspace removal deletes a top-level directory symlink as a link, never chmods its target, and names the real error"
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
risk_surface: safety
complexity: low
requires_adr: false
requires_diagram: false
tags:
  - workspace-maker
  - symlink
  - consumer-install
files_touched:
  - templates/scripts/worktree_remove_checks.py
  - templates/scripts/worktree_remove.py
  - unit_tests/build_orchestration/test_worktree_remove_directory_symlink.py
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

# 05: Workspace removal deletes a top-level directory symlink as a link, never chmods its target, and names the real error

## Actor / Goal
In order to clear a workspace whose root holds a directory symlink (DIAGraph's build creates
`.gemini -> .leafcutter/gemini`), we need removal to delete the link itself, so that `remove` finishes
in one request, never changes the mode of whatever the link points at, and, when something really
cannot be deleted, says why instead of blaming a running program.

## Context
Source: [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md), item 5.
Line numbers verified against `origin/main` `19c9dc77`.

- `templates/scripts/worktree_remove_checks.py:154-175` `delete_children_first` (docstring: "A folder
  link is removed as a link"). `:166-168` correctly keeps a link away from `rmtree`, but `:169`
  `func = os.rmdir if os.path.isdir(item) else os.unlink` follows the link, so a directory symlink gets
  `os.rmdir`, which fails on POSIX with `NotADirectoryError`.
- `:134-143` `rmtree_onerror` retries the same `os.rmdir` after `os.chmod(target, stat.S_IMODE(os.lstat(target).st_mode) | stat.S_IWRITE)`
  (`:140`). `os.chmod` follows the link, so the link's own `lstat` mode (0o777) is written onto the
  link's **target**.
- `:146-151` `named_failures` also uses `os.path.isdir`, so a failed link is classed as a folder.
- `templates/scripts/worktree_remove.py:227-234` `_collect`: the second failure is logged at `:233`
  and appended to `failed`; `:250-251` turns it into "Could not remove all of ... (a program may hold
  files): could not delete .gemini"; `:257-263` `_delete_tree` wraps that as `PROCESS_HOLDS_FILES`.
  The code names a running program as the cause, which is wrong here.
- Observed in DIAGraph: `PROCESS_HOLDS_FILES: ... could not delete .gemini`; deleting the link by hand
  and asking again finished the removal.

## Design decision
- In `delete_children_first`, decide on `os.path.islink(item)` first: on POSIX remove a link with
  `os.unlink`; on Windows try `os.unlink`, then `os.rmdir` (directory links and junctions need it).
  Only a real directory goes to `rmtree`; only a real file goes to `os.unlink`.
- `rmtree_onerror` never chmods a link: skip the chmod when `os.path.islink(target)`, or use
  `follow_symlinks=False` where the platform supports it.
- `named_failures` classifies with `os.path.islink` / `os.path.isdir(...) and not islink`.
- The refusal keeps the `PROCESS_HOLDS_FILES` code (it is in the answer contract) but its message
  carries the OS error for each named item (exception class and `strerror`), instead of only "a
  program may hold files", so a reader can tell a held file from any other cause.

## Acceptance Criteria
- [ ] AC-1: A workspace whose root holds a relative directory symlink is removed in one `remove`
      request: the answer is ok and the workspace path no longer exists.
- [ ] AC-2: A directory symlink in the workspace that points OUTSIDE the workspace is removed as a link;
      the outside directory keeps its mode bits and its contents.
- [ ] AC-3: When an item cannot be deleted, the `PROCESS_HOLDS_FILES` message names that item and its
      OS error.

## AC Coverage

| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |
| AC-3 | | | |

## Test Requirements

Tests 1 and 2 run the DEPLOYED maker with the shared fixtures as they are (`deployed_maker_path()`,
`run_maker`, `make_project` from `unit_tests/build_orchestration/_workspace_maker_fixtures.py` /
`_workspace_maker_builders.py`): `ensure` a clean workspace, then create the link at its root and
`remove` it. Skip both on platforms without `os.symlink` permission. Test 3 calls
`worktree_remove.delete_whole_folder` from the deployed copy with `os.unlink` patched to raise
`OSError(errno.EIO, "Input/output error")` for one named file. On `19c9dc77`, test 1 must be red with
`PROCESS_HOLDS_FILES` naming `.gemini`, test 2 red on the outside directory's mode changing to include
the write bits it did not have, test 3 red because the message carries no OS error.

```yaml
tests:
- name: test_remove_deletes_top_level_directory_symlink_in_one_request
  file: unit_tests/build_orchestration/test_worktree_remove_directory_symlink.py
  covers: [AC-1]
  asserts: With <workspace>/.gemini -> .leafcutter/gemini (relative, to a directory), remove answers ok and os.path.lexists(workspace) is false.
  framework: unittest
  type: integration
  angle: failure
- name: test_remove_never_chmods_or_empties_the_link_target
  file: unit_tests/build_orchestration/test_worktree_remove_directory_symlink.py
  covers: [AC-2]
  asserts: A link <workspace>/outside -> <tmp>/keep, where keep is a directory with mode 0o555 holding one file, is removed; afterwards keep still has mode 0o555 and still holds the file.
  framework: unittest
  type: integration
  angle: boundary
- name: test_undeletable_item_message_names_the_os_error
  file: unit_tests/build_orchestration/test_worktree_remove_directory_symlink.py
  covers: [AC-3]
  asserts: The returned reason names the patched file's workspace-relative path and contains "Input/output error" (or OSError / EIO).
  framework: unittest
  type: unit
  angle: criterion
```

## Implementation Tasks
- [ ] `delete_children_first`: link-first dispatch (POSIX unlink; Windows unlink then rmdir).
- [ ] `rmtree_onerror`: no chmod through a link.
- [ ] `named_failures`: classify links as links; carry the OS error per item into the message built in `delete_whole_folder`.
- [ ] DECISION HISTORY entries in both files.
- [ ] Make the red tests green; run the `unit_tests/build_orchestration/test_bo_4300e*` and `test_bo_4300a_2.py` suites.

## Risk & Safety
- Touches money? No.
- Touches data? Deletion code. The change makes it delete LESS through links: a link's target is never
  entered, emptied or chmodded. Anything outside the workspace stays untouched (AC-2 proves it).
- `worktree_remove.py` is 485 lines, over the file-size limit; keep the message change small, or put the
  per-item error formatting in `worktree_remove_checks.py` (246 lines).
- Reversible: revert the commit.

## Comments

_(Append-only log -- leave blank when authoring.)_
