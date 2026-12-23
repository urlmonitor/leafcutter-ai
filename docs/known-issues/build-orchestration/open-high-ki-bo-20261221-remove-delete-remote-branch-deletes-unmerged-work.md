---
title: "KI-BO-20261221-remove-delete-remote-branch-deletes-unmerged-work — the maker counts a pushed branch as sent, so `remove --delete-remote-branch` deletes a pushed but unmerged branch, and its commits end up on no branch anywhere"
description: "high (latent) — worktree_remove.py:_unsent_commits (:119-136) excludes commits reachable from origin/<branch>, so a pushed branch passes the unsent check. With --delete-remote-branch, _clear_checked (:430-440) then pushes the branch's deletion (:336-344) and deletes the folder. Commits that were on that branch alone are gone from every branch. No caller passes the flag today; the redesign will."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - worktree_manager
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-close-worktree-bypasses-the-maker-safeguards.md
---

# KI-BO-20261221-remove-delete-remote-branch-deletes-unmerged-work — "sent" is not "merged"

- **Severity:** high, latent. No template passes `--delete-remote-branch` today (grep over `templates/` finds it only in `worktree.py`). The redesign makes finalize and the clean-up pass delete the hub branch, and `/close-worktree` already deletes it by hand (see `KI-BO-20261221-close-worktree-bypasses-the-maker-safeguards`).
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-21.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/scripts/worktree_remove.py` on `origin/main` `3c7739948`: `_unsent_commits` `:119-136`, `_unsafe_hub_branch` `:323-333`, `_delete_hub_branch` `:336-344`, `_clear_checked` `:430-440`.

## What happens

1. The unsent check lists commits on `HEAD` that are reachable from neither `origin/main` nor `origin/<branch>` (`:130-132`). Once the branch is pushed, its commits are reachable from `origin/<branch>`, so the list is empty and the clearing is authorised.
2. With `--delete-remote-branch`, `_clear_checked` first runs `git push origin --delete <branch>` (`:432`, `:341`), then deletes the folder (`:434`).
3. The only guard on the deletion is `_unsafe_hub_branch`: it refuses `main`, `master`, the hub's default branch, and an empty or option-like name (`:325-332`). Nothing checks that the branch's commits are on `main`.

A pushed branch whose PR is still open, red, or was closed unmerged is deleted along with the local copy. The commits survive only as GitHub's `refs/pull/<n>/head`, when a PR exists, which no tool here reads back.

## Fix direction

Decision D2 of the redesign (2026-12-21): the hub branch is deleted only once its commits are confirmed on `main`. This holds for every clearer (finalize, the clean-up pass, `/worktree`, `/close-worktree`). The check belongs in the maker, so no caller can skip it. A squash merge leaves the commits off `main` by hash, so "confirmed on main" has to cover the merged PR's state as well as reachability.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: workspace-lifecycle flow, step `delete-hub-branch` and its refusal branch | the maker refuses to delete a hub branch whose work is not on main (including after a squash) | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
