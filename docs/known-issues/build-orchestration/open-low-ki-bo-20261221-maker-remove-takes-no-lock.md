---
title: "KI-BO-20261221-maker-remove-takes-no-lock — the maker's ensure holds a per-work lock but remove takes none, so a clearing and an ensure (or two clearings) of the same work can interleave between the safety check and the deletion"
description: "medium (indexed low) — worktree_ensure_state.py:ensure_lock (:200-224) creates one lock file per (project, kind, slug). worktree_remove.py takes no lock (its only 'lock' match is git's --no-optional-locks). Its checks (programs, unsent work) run at one point in time (:422-427) and the deletion follows in _clear_checked (:430-440). With automatic clearing planned (decision D1), several clearers can act on the same work."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-medium-ki-bo-20261030-maker-cannot-remove-a-half-removed-workspace.md
---

# KI-BO-20261221-maker-remove-takes-no-lock — remove does not join ensure's lock

- **Severity:** medium (indexed low). Today a person starts every clearing, so collisions need two sessions on the same work. The redesign adds unattended clearing (finalize and a clean-up pass), which raises the odds.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-21. No collision observed.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/scripts/worktree_ensure_state.py:200-224` (`lock_path`, `ensure_lock`) and `templates/scripts/worktree_remove.py:397-440` (`remove`, `_clear_checked`) on `origin/main` `3c7739948`.

## What happens

- `ensure` takes an exclusive lock file per work identity under `.leafcutter-locks/`, outside the workspace, and waits a bounded time for it (`ensure_lock`).
- `remove` runs the program check and the unsent check (`:422-426`), then deletes the hub branch when asked, marks the record `clearing` and deletes the folder (`:432-434`). None of this holds that lock.
- Interleavings this allows: an `ensure` that finishes or re-adopts a workspace while `remove` is deleting it; a session that commits into the workspace after the unsent check passed and before the folder is gone; two clearers both passing the checks and both deleting (the second then meets a half-removed folder, see `KI-BO-20261030-maker-cannot-remove-a-half-removed-workspace`).

## Fix direction

`remove` takes the same per-identity lock as `ensure` for the whole span from its first check to its last deletion, and answers `IN_PROGRESS` when it cannot get it. The lifecycle flow treats that answer as "try later", never as a failure.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: workspace-lifecycle flow, step `clear`, branch `in-progress` | remove holds the work's lock from check to deletion; a held lock is answered, not raced | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
