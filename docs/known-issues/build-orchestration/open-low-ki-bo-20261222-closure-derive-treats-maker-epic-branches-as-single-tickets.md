---
title: "KI-BO-20261222-closure-derive-treats-maker-epic-branches-as-single-tickets — finalize's closure step recognises an epic only by a branch starting with EPIC-, but the workspace maker names epic branches epic/<slug>, so an epic built in a maker workspace cannot be closed"
description: "medium (indexed low) — _fcs_derive.py:176 sets branch_kind 'epic' only when the branch starts with 'EPIC-', and _in_epic_folder (:132-134) looks for tickets/<lane>/epics/<branch>/. finalize-feature.js:485 passes the maker workspace's branch (epic/<slug>). An epic branch therefore takes the single-ticket path, finds no leafcutterTicket record (:119-129) and halts as undeterminable (built_for_unknown, :286-287). Fails closed; latent today, live once finalize finds the real workspace."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-opens-a-new-empty-workspace.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-one-piece-of-work-gets-several-workspace-names.md
---

# KI-BO-20261222-closure-derive-treats-maker-epic-branches-as-single-tickets — epic detection misses maker branch names

- **Severity:** medium (indexed low). It fails closed: finalize halts at the closure step and closes nothing wrongly. But no epic built in a maker workspace can be finalized.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-22 while reviewing the finalize v2 flow. Not observed in a run, because finalize today opens a new `feature/<argument>` workspace instead of the epic's own (KI-BO-20261221-finalize-opens-a-new-empty-workspace).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `scripts/build_orchestration/_fcs_derive.py:132-134` (`_in_epic_folder`), `:172-180` (`_skeleton`, `branch_kind`), `:280-287` (`derive`); `templates/workflows-js/finalize-feature.js:485` (`BRANCH = workspaceBranch(...)`) and `:1248` (the `derive --branch ${BRANCH}` call), on base `origin/main` `3c7739948`.

## What happens

1. The workspace maker names an epic's branch `epic/<slug>` (for example `epic/checkout-retry` for `EPIC-CheckoutRetry`).
2. finalize passes that branch to `finalize_closable_set.py derive --branch`.
3. `_skeleton` sets `branch_kind` to `epic` only when the branch starts with `EPIC-`, so it is `single_ticket`.
4. The single-ticket path reads `git config branch.epic/<slug>.leafcutterTicket`. The maker records that key for ticket workspaces only, so it is absent, and `derive` answers `undeterminable` / `built_for_unknown`. finalize halts.
5. Even with the kind fixed, `_in_epic_folder` would look for `tickets/<lane>/epics/epic/<slug>/`, which never matches the epic folder `EPIC-CheckoutRetry/`.

## Fix direction

Decide the branch kind and the epic folder from the workspace's record (its `work_id`, decision D4), not from the branch name. The finalize v2 flow passes the work identity it located to the closure step.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D4: one identity per piece of work, recorded on the workspace). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: finalize-feature flow v3, step `prepare-merge` (closure derive) | the closure step reads the epic/ticket identity from the workspace record; an epic built in a maker workspace yields its epic tickets | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
