---
title: "KI-BO-20261221-finalize-step-7-removal-is-unverified — step 7 asks worktree-agent in free text to 'remove the worktree', reads only removed and conflict_pids from its reply, and ends the run ok when nothing was removed"
description: "high — finalize-feature.js:1771-1818. The existence probe asks status-checker to read `git worktree list`, which is the wrong question for a maker clone, and assumes exists=true on a bad reply. The removal is a prose request, not the maker's remove command, so the maker's answers (UNSENT_WORK with its discard token, PROCESS_HOLDS_FILES, NOT_FOUND) never reach the workflow. A failed removal is logged and the run still returns status ok."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-clears-before-the-merge-is-confirmed.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260927-status-checker-runs-workflow-shell-commands.md
---

# KI-BO-20261221-finalize-step-7-removal-is-unverified — a removal that did not happen ends the run ok

- **Severity:** high. The run's own answer cannot be trusted on whether the workspace is gone or why not. A leftover workspace looks the same as a removed one, and a refusal that names unsent work is reduced to `removed: false`.
- **Status:** open, **partly fixed 2026-12-22** by PR #1559 (AC `BO-4300g-3-ii`): Step 7 now sends the maker's own `remove` command, only after the merge is confirmed, and reads the maker's JSON answer by code instead of a worktree-agent reply. Still open: the person-asked path for unsent work (decision D1) and the pause when nobody answers (decision D3), and the run's answer stating removed, kept and why. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-21.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/finalize-feature.js:1765-1818` on `origin/main` `3c7739948`.

## What happens

1. **Probe.** A `status-checker` dispatch runs `git -C <root> worktree list --porcelain` (`:1771-1776`). Maker workspaces are clones, not linked worktrees. A malformed reply is read as `exists: true` (`:1779`).
2. **Removal.** `worktree-agent` gets the text "Remove the worktree at <root>. If conflict_pids are reported, surface them verbatim and stop." (`:1787-1793`). It is not the maker's `remove` command line, so which command runs, with which flags, is up to the agent.
3. **Reading the reply.** Only `removed` and `conflict_pids` are read (`:1794`). A bad reply becomes `{removed: false, conflict_pids: []}`. The maker's refusal codes and its `discard_token` are not looked at.
4. **The ending.** With no conflict pids, `completedSteps.push(7)` runs and the outcome is "Worktree removal failed — no removal made" (`:1813-1817`). The function still returns `status: "ok"` (`:1823-1824`).

## Fix direction

Clearing goes through one path: the maker's `remove --kind K --slug S`, run as one exact command line by `shell-runner` (ADR-070), with the maker's JSON answer read by code. Every refusal is its own outcome, not a boolean. Decision D1: when the clearing is not provably safe, the person is asked, with what would be lost named. Decision D3: if nobody answers, finalize pauses and changes nothing.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| BO-4300g (L2) | finalize clears only through the maker | todo (to be re-derived from the flows) |
| planned: workspace-lifecycle flow, step `clear` and its refusal branches | one removal path; each maker answer handled as its own outcome | not yet written |
| planned: finalize-feature v2 flow, step `clear-workspace` | the run's answer states removed, kept and why, or paused | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
