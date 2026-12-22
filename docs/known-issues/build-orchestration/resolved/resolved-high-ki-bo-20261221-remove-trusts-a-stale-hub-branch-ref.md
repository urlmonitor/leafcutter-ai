---
title: "KI-BO-20261221-remove-trusts-a-stale-hub-branch-ref — the maker's remove fetches without --prune, so after a branch is deleted on the hub its stale remote-tracking ref still makes the commits count as sent, and remove deletes the only copy of unmerged work without asking"
description: "high, reproduced — worktree_remove.py:146 runs `git fetch --no-write-fetch-head origin` with no --prune, and _unsent_commits (:130-132) excludes every commit reachable from refs/remotes/origin/<branch>. Reproduced on 2026-12-21 in throwaway repos: a commit pushed to a branch that was then deleted on the hub was removed with code OK and `discarded: {commits: []}`. It was left on no branch anywhere. With the stale ref pruned first, remove refused with UNSENT_WORK."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-22'
components:
  - worktree_manager
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-remove-delete-remote-branch-deletes-unmerged-work.md
---

# KI-BO-20261221-remove-trusts-a-stale-hub-branch-ref — unmerged work deleted silently after its hub branch went away

- **Severity:** high. Work is lost silently: the answer is `OK` with an empty `discarded` list, so neither the caller nor the person is told.
- **Status:** **RESOLVED 2026-12-22** by PR #1559 (merge commit `7042cadb4`): the maker's `remove` fetch now runs `git fetch --prune --no-write-fetch-head origin`, and its fallback for older git runs `git fetch --prune origin`. AC `BO-4300e-2-xv`, covered by `unit_tests/build_orchestration/test_bo_4300e_2_xv.py` (a real bare hub with the branch deleted on it still reports the unpushed commit). Original line, preserved: open, reproduced. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)). The proposed read-only `check` verb in the Fix direction is not part of this fix; it stays a redesign item.
- **Occurrences:** 1 reproduction (2026-12-21, throwaway repos under `/tmp/claude-scratch/repro-prune/`, built with the maker tests' own `make_project(layout="dev")` from `unit_tests/build_orchestration/_workspace_maker_fixtures.py`). Not yet seen in real use.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/scripts/worktree_remove.py` on `origin/main` `3c7739948`: `_fetch_origin` `:139-151` (the fetch at `:146` and its fallback at `:151`, neither prunes), `_unsent_commits` `:119-136`. Only `ensure`'s first sync prunes (`worktree_ensure_steps.py:194`).

## When it happens

A branch is pushed and then deleted on the hub without being merged. That covers a PR closed unmerged whose branch is then deleted, a branch deleted by hand, and a branch removed by a hub-side clean-up. The workspace's `refs/remotes/origin/<branch>` keeps pointing at the old head, because no later fetch prunes it.

## Reproduction

1. `worktree.py ensure --kind scratch --slug prune-a`, commit `cd5f1999` in the workspace, then `git push -u origin scratch/prune-a`.
2. On the hub: `git branch -D scratch/prune-a`. The workspace's `refs/remotes/origin/scratch/prune-a` still resolves to `cd5f1999`.
3. `worktree.py remove --path <workspace>` with no token answers:
   `{"status": "ok", "removed_path": ".../scratch/prune-a", "discarded": {"commits": [], "files": []}, "code": "OK"}`
4. Afterwards the folder is gone. The project does not have the object. On the hub, `for-each-ref --contains cd5f1999` prints nothing and `fsck --unreachable --no-reflogs` lists it as an unreachable commit, so the next gc may delete it.

**Control:** the same steps with `git fetch --prune origin` run in the workspace before `remove` give `{"status": "refused", "code": "UNSENT_WORK", "unsent": {"commits": ["1b8e5d95..."]}, "discard_token": "..."}`, and the workspace is kept.

## Fix direction

`remove`'s fetch prunes (`git fetch --prune origin`), so "sent" means "on a branch that exists on the hub now". A regression test should reproduce the steps above. Under the redesign's decision D1, the read-only `check` verb (proposed) must use the same pruned view.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| BO-4300e-2-xv | "sent" judged against the hub's current branches (pruned fetch); a branch deleted on the hub no longer hides unpushed commits | done (PR #1559) |
| planned: workspace-lifecycle flow, step `prove-safe` (and the proposed `check` verb) | the same pruned view in the read-only `check` verb | not yet written (redesign item, not needed to resolve this entry) |
