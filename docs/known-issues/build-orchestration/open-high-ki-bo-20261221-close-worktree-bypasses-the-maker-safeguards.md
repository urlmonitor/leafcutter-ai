---
title: "KI-BO-20261221-close-worktree-bypasses-the-maker-safeguards — /close-worktree kills processes and deletes *.log files before the maker's safety check, and afterwards deletes the GitHub branch by hand by default, with no check that it was merged"
description: "high — templates/workflows/close-worktree.md. Phase 3.5 runs sweep_processes.py (SIGTERM, then SIGKILL; deletes files matching *.log) before Phase 4's maker remove, whose refusals (UNSENT_WORK, PROCESS_HOLDS_FILES) would have left the workspace alone. The sweep is called by a cwd-relative path, leafcutter/scripts/worktree/sweep_processes.py, and the script exists only in the package's own scripts/, not templates/. Phase 5 runs `git push origin --delete <branch>` by default, outside the maker's protected-branch guard and with no merged check."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-remove-delete-remote-branch-deletes-unmerged-work.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20260925-commit-agent-pkill-kills-parallel-test-runs.md
---

# KI-BO-20261221-close-worktree-bypasses-the-maker-safeguards — destructive steps run before and around the maker's checks

- **Severity:** high. A branch that was pushed but not merged is deleted on GitHub by default, and processes are killed and logs deleted even when the maker then refuses the clearing.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the command on 2026-12-21.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows/close-worktree.md` on `origin/main` `3c7739948`: Phase 3.5 `:68-101`, Phase 4 `:107-114`, Phase 5 `:121-127`. `scripts/worktree/sweep_processes.py` (`_terminate_process` `:253-282`, `sweep_log_files` `:389-410`).

## What happens

1. **Phase 3.5, before any safety check.** `python leafcutter/scripts/worktree/sweep_processes.py "<workspace-path>" --config ...` (`:83`) terminates every process it finds working in the workspace (SIGTERM, then SIGKILL) and deletes files matching `log_globs`, by default `*.log` (`sweep_processes.py:47`). The path is relative to the current folder and assumes the package folder is named `leafcutter/`. The script is not in `templates/`, so a consumer install may not have it at all.
2. **Phase 4.** The maker's `remove` runs its own program check (`PROCESS_HOLDS_FILES`) and unsent-work check (`UNSENT_WORK`). If it refuses, the workspace stays, but the processes are already killed and the logs already deleted.
3. **Phase 5.** "Default policy: delete the remote branch unless the user explicitly opts out" (`:121`), done with `git push origin --delete <branch-name>` (`:125`). This bypasses the maker's `_unsafe_hub_branch` guard, and nothing checks that the branch's commits are on `main`.

## Fix direction

One removal path: the maker's `remove`, which already refuses on programs that hold files and on unsent work, so no command kills processes first. Decision D2 of the redesign (2026-12-21): the hub branch is deleted only once its work is confirmed on main, by the maker, for every clearer. `/close-worktree` either becomes a thin caller of that path or is retired in favour of `/worktree`.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: workspace-lifecycle flow, step `clear` | the only removal path; no kill or log deletion before its checks | not yet written |
| planned: workspace-lifecycle flow, step `delete-hub-branch` | hub branch deleted only when merged, by the maker | not yet written |
| planned: embedding flow for /worktree and /close-worktree | the interactive commands call that path and nothing else | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
