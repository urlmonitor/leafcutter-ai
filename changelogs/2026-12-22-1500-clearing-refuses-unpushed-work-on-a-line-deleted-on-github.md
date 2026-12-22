---
title: "Clearing a workspace refuses unpushed commits on a line that was deleted on GitHub"
date: "2026-12-22"
time: "15:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "Builds BO-4300e-2-xv. The workspace maker's remove verb fetched origin without --prune before it decided which commits were unsent. When a branch had been pushed once and was later deleted on GitHub, this machine kept a stale refs/remotes/origin/<branch>, every commit reachable from it counted as sent, and remove answered ok and deleted a workspace that held unpushed work. Both fetches now prune, so a line that no longer exists on the hub cannot vouch for anything."
description: "templates/scripts/worktree_remove.py: in _fetch_origin the primary fetch is now 'git fetch --prune --no-write-fetch-head origin' and the fallback 'git fetch --prune origin'. Pruning removes only remote-tracking refs under refs/remotes/origin/; no local branch, worktree registration or file changes, and the fallback still restores the previous FETCH_HEAD. AC store: BO-4300e-2-xv added (L3 under BO-4300e-2), work_status done, covered by unit_tests/build_orchestration/test_bo_4300e_2_xv.py (2 covers-tagged tests against a real bare hub: a branch deleted on the hub leaves its tip unsent, and a control with the branch alive leaves nothing unsent). BO-4300e-2 covered_by gains BO-4300e-2-xv."
commits:
breaking: false
---

## Entry

Clearing a workspace no longer throws away commits that only looked sent. If a branch
was pushed once and later deleted on GitHub, the workspace maker used to treat its
commits as safely on GitHub, report nothing unsent, and delete the workspace. It now
refreshes its view of GitHub properly first, sees that the branch is gone, and refuses
to clear the workspace while those commits exist only on this machine.
