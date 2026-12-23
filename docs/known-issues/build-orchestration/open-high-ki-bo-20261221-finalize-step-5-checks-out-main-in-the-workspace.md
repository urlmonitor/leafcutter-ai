---
title: "KI-BO-20261221-finalize-step-5-checks-out-main-in-the-workspace — 'sync local main' runs checkout main and pull inside the finalize workspace, so the user's own main is never synced and step 7's unsent check then examines main instead of the work's branch"
description: "high — finalize-feature.js:1691-1707 tells status-checker to run git -C <WORKTREE_ROOT> checkout main and pull. WORKTREE_ROOT is the finalize workspace (a maker clone), not the user's checkout, and the outcome still reads 'Local main synced'. With HEAD attached to main, worktree_remove.py:_unsent_commits (:124-129) checks main against origin/main and never looks at the work's branch, so commits on that branch that were never pushed would not be reported. Inferred from the code."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - build_orchestration
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260927-status-checker-runs-workflow-shell-commands.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-step-7-removal-is-unverified.md
---

# KI-BO-20261221-finalize-step-5-checks-out-main-in-the-workspace — the wrong main, and a blinded safety check

- **Severity:** high. The step reports a sync it did not do, and it switches the workspace off its branch right before that workspace's safety check runs.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)). That the step is sent to `status-checker` is already recorded in `KI-BO-20260927-status-checker-runs-workflow-shell-commands`. This entry is about what it does.
- **Occurrences:** structural. Found by reading the code on 2026-12-21. The effect on step 7 is inferred, not reproduced.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/finalize-feature.js:1685-1707` and `templates/scripts/worktree_remove.py:119-136` on `origin/main` `3c7739948`.

## What happens

1. Step 5 runs `git -C "<WORKTREE_ROOT>" checkout main`, then `pull`, then `log -1` (`:1692-1695`). `WORKTREE_ROOT` is the workspace finalize got from the maker (`:486`), so the clone moves off the work's branch onto `main`. The checkout the user works in is not touched.
2. A failed checkout (a dirty tree, for example) returns an unparseable reply. `headSha` becomes `null`, and the step still ends with "Local main synced: HEAD unknown" (`:1701-1707`).
3. In step 7 the maker's unsent check reads `HEAD`. It adds the recorded branch only when `HEAD` is detached (`worktree_remove.py:124-129`). `HEAD` is attached to `main`, so the check compares `main` with `origin/main` and does not look at the work's branch. Commits on that branch that were never pushed would not be reported, and the workspace would be cleared.

## Fix direction

Syncing the user's main is not finalize's job inside a workspace. The redesign decides whether it happens at all and, if it does, in which checkout, and the workspace stays on its own branch until it is cleared. Separately, the maker should check the recorded branch, not only `HEAD`, whatever `HEAD` points at.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: finalize-feature v2 flow, step `sync-main` (or its removal) | no checkout inside the workspace; any sync names the checkout it acts on | not yet written |
| planned: workspace-lifecycle flow, step `prove-safe` | the unsent check always covers the recorded branch | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
