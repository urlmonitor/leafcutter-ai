---
title: "KI-BO-20261221-finalize-clears-before-the-merge-is-confirmed — step 4 only queues the merge with `gh pr merge --auto`, records 'merged' without reading the reply, and step 7 removes the workspace whether or not the PR merged"
description: "high — finalize-feature.js:1673-1682 asks the pull-request agent for `gh pr merge <n> --merge --auto`, never parses mergeResult, and writes the outcome 'PR #n merged to main' unconditionally. Step 7 probes the PR state (:147) but uses the answer only to word a note about unpublished learnings; the removal at :1787 runs either way. A PR whose checks then fail is left open with its workspace gone and a report that says merged."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-step-7-removal-is-unverified.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260927-status-checker-runs-workflow-shell-commands.md
---

# KI-BO-20261221-finalize-clears-before-the-merge-is-confirmed — the workspace goes whether or not the PR merged

- **Severity:** high. Nothing is lost while the branch stays on GitHub, but the run reports a merge that may never happen, and the workspace to fix a red PR in is gone.
- **Status:** open, **partly fixed 2026-12-22** by PR #1559 (AC `BO-4300g-3-ii`): Step 7 now reads the PR state (`gh pr view <n> --json state`) and removes the workspace only when it is `MERGED`; an open, closed or unreadable state keeps the workspace and the run says why. Still open: Step 4 still only queues the merge with `--auto` and records "merged" without reading the reply (point 1 and 2 under "What happens"). Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-21. Not yet seen in a run.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/finalize-feature.js` on `origin/main` `3c7739948`: step 4 `:1673-1682`, step 7 PR probe `:141-163`, step 7 removal `:1771-1818`.

## What happens

1. **Step 4 queues, it does not merge.** The prompt is `gh pr merge ${prNumber} --merge --auto` (`:1674`). `--auto` enables auto-merge: GitHub merges later, once required checks pass, or never. The agent is asked to "wait for the merge to complete", which nothing checks.
2. **The reply is not read.** `mergeResult` is stored and returned. No line parses it for `merged` or `sha`. `completedSteps.push(4)` and `outcome('Step 4 of 9', 'PR #n merged to main')` run unconditionally (`:1681-1682`).
3. **Step 7 knows and ignores it.** The comment at `:141` says "Step 4's merge is not trusted, so the PR state is probed". The probe's `merged` flag only chooses the wording of the unpublished-learnings note (`:165-166`). The removal dispatch at `:1787` follows in every case.
4. **The final answer is `status: "ok"`** with `merge_result` passed through (`:1823-1828`).

Today the maker's own check keeps the commits: a pushed branch counts as sent (`worktree_remove.py:130-132`), so the removal goes ahead, and the commits survive on `origin/<branch>`. If GitHub's delete-on-merge or a later `--delete-remote-branch` (see `KI-BO-20261221-remove-delete-remote-branch-deletes-unmerged-work`) removes that branch, nothing keeps them.

## Fix direction

Decision D1 of the redesign (2026-12-21): a workspace is cleared automatically only when it is provably safe, which means the merge is confirmed on GitHub (PR state `MERGED`, merge commit on `origin/main`) and the maker finds nothing unsent, decided by code and not by an agent's reply. A PR that is not merged yet leaves the workspace in place and the run says so. It does not report a merge.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| BO-4400a (L1) | "once your work lands, its workspace is gone" | todo |
| planned: finalize-feature v2 flow, step `confirm-merge` | merge confirmed on GitHub before anything is cleared; an unmerged PR is reported as unmerged | not yet written |
| planned: workspace-lifecycle flow, step `prove-safe` | the code check that decides "provably safe" | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
