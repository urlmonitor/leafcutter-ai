---
title: "KI-BO-20261221-workspaces-accumulate-because-no-workflow-clears-them — plan-feature, the build workflows, quick-fix and the fast lane all open workspaces and none clears one; only interactive commands do, and the clean-up pass for landed work does not exist"
description: "high — every unattended workflow calls the maker's ensure (plan-feature.js:1981, build-epic.js:303, build-feature.js:1595, build-ticket.js:1373, quick-fix.js:244, fast-lane-ship.js:778). The only remove calls are finalize's step 7 and its scratch clean-up, /ship, /close-worktree and /worktree, all started by a person. BO-4400g-2's pass for landed work is todo and has no code. 18 workspaces stood on this machine on 2026-12-21 while C: had 3 GB free."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-opens-a-new-empty-workspace.md
---

# KI-BO-20261221-workspaces-accumulate-because-no-workflow-clears-them — workspaces are made by six workflows and cleared by none

- **Severity:** high. Each workspace is a full clone with its own install. They pile up until the disk is full, which on WSL breaks the editor and Claude itself.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** continuous. On 2026-12-21, 18 workspaces stood under `leafcutter-ai-worktrees/` (kinds `ac`, `epic`, `feature`, `fastlane`), and the session-start hook reported 3 GB free on C:. Which of them have landed was not checked.
- **First seen:** 2026-12-21 (as a KI. The disk symptom has been in the session notes for months.) · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/*.js` and `templates/workflows/close-worktree.md`, `templates/skills/ship/SKILL.md` on `origin/main` `3c7739948`.

## What happens

**Opened by** (maker `ensure`): `plan-feature.js:1981` (kind `ac`), `build-epic.js:303` (`epic`), `build-feature.js:1595` (`epic`/`ticket`), `build-ticket.js:1373` (`ticket`), `quick-fix.js:244` (`feature`), `fast-lane-ship.js:778` (`fastlane`).

**Cleared by** (maker `remove`), every one started by a person:

- `/finalize-feature` step 7, which reaches the wrong workspace (`KI-BO-20261221-finalize-opens-a-new-empty-workspace`), plus its own scratch copies (`_shared/workspace-answer.js:287-290`);
- `/ship` (`templates/skills/ship/SKILL.md:53`);
- `/close-worktree` (`templates/workflows/close-worktree.md:112`);
- `/worktree` through `worktree-agent`.

No unattended workflow clears a workspace after its work lands, and fast-lane and quick-fix runs end at an open PR with no follow-up. `BO-4400g-2`, the pass that clears workspaces whose work has landed, is `todo`, and no code for it exists (no `clear-landed` or `worktree_landed` in `templates/` or `scripts/`).

## Fix direction

Decision D1 of the redesign (2026-12-21): clearing is automatic when provably safe (merge confirmed on GitHub and nothing unsent, decided by code). The person is asked only when something would be lost or cannot be proven. That needs a clean-up pass that finds landed work by its recorded identity (D4), plus a defined place in each workflow where clearing happens or is handed to that pass.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| BO-4400a (L1) | "once your work lands, its workspace is gone, no wrap-up step needed" | todo |
| BO-4400g-2 (L2) | the pass that clears landed work | todo (to be re-derived from the flows) |
| planned: workspace-lifecycle flow, step `landed-pass` | finds landed workspaces by identity and clears the provably safe ones | not yet written |
| planned: embedding flows (plan-feature, build-*, quick-fix, fast lane, /worktree) | each workflow's workspace has a defined end | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
