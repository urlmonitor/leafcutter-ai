---
title: "KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures — when the maker kills a git command at its time limit, the lock files and half-written files it leaves make every later request for that workspace fail; BO-4300d-2-iv clears ref locks only, and only on a half-made workspace"
description: "medium — on 2026-12-23 (Windows, fast-lane runs DK-700f-5 and DK-700d-3-ii) a workspace clone held 1,302 stale ref .lock files, after which every fetch reported 'fetching ref ... failed: reference already exists' for about 155 refs; another held a stale .git/index.lock and 71 half-written untracked files, so checkout refused with 'untracked working tree files would be overwritten'. BO-4300d-2-iv (b82489b38) makes sync_with_hub delete .git/refs/**/*.lock and packed-refs.lock in a new or half-made workspace; nothing in the maker removes .git/index.lock or the half-written files of a killed checkout, and a ready workspace's refresh never clears locks."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/how-to/get-a-workspace.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261223-maker-time-limits-too-short-on-windows.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261223-fetch-prune-fails-reference-already-exists.md
---

# KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures — a git command killed at the maker's time limit breaks every later run

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Every later `ensure` for the workspace refuses, loudly, until a person
  removes the debris or clears and recreates the workspace. Nothing wrong is made.
- **Status:** open, no AC. Partly addressed by `BO-4300d-2-iv` (see "What is already fixed").
- **Occurrences:** 2 workspaces on 2026-12-23, Windows, during the fast-lane runs `DK-700f-5`
  and `DK-700d-3-ii`. Both followed git commands killed at the maker's 60 s limit
  (`KI-BO-20261223-maker-time-limits-too-short-on-windows`).
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`; deployed copies identical):
  - `templates/scripts/worktree_git.py:128-143`, `run_git`: `subprocess.run(..., timeout=...)`.
    On a timeout Python kills the git process and nothing cleans up after it: no lock is removed,
    no half-written file is undone.
  - `templates/scripts/worktree_ensure_steps.py:184-202`, `_drop_stale_ref_locks`, called first
    in `sync_with_hub` (`:213`): removes only `.git/refs/**/*.lock` and `.git/packed-refs.lock`.
    `sync_with_hub` runs only on the path that sets up a not-yet-checked-out workspace
    (`templates/scripts/worktree.py:82`, `_checkout_line`) and in `worktree_migrate_carry.py:195`.
  - `templates/scripts/worktree_ensure_steps.py:228-230`, `refresh_main`: the ready-workspace
    fetch. It does not clear ref locks.
  - `templates/scripts/worktree.py:188-191`: a half-made workspace (`state: creating`) whose index
    holds no files is checked out again through `_checkout_line` with `discard=False`, so a clone
    left by an earlier request is kept. Nothing on that path removes `.git/index.lock` or
    untracked files a killed `checkout` half wrote, so `checkout --no-track -B`
    (`worktree_ensure_steps.py:271`) refuses.

## Symptom

1. **Ref locks.** The workspace clone held 1,302 stale ref `.lock` files. Every fetch then reported
   `fetching ref ... failed: reference already exists` for about 155 refs, and `ensure` refused
   `FETCH_FAILED`.
2. **Index lock and half-written files.** Another workspace held a stale `.git/index.lock` and 71
   half-written untracked files. `ensure` refused at checkout with
   "untracked working tree files would be overwritten".

## What is already fixed

`BO-4300d-2-iv` (commit `b82489b38`, "half-made workspace recovers from left-over ref locks",
merged to `main` on 2026-12-23) deletes leftover ref locks in a new or half-made workspace before
its fetch. It came from branch `feature/workspace-stale-ref-locks`, which is merged; it filed no
known issue, so there was no entry to add this to. It does not cover:

- `.git/index.lock`, or the untracked files of a killed checkout (symptom 2);
- a **ready** workspace, whose refresh (`refresh_main`) never clears locks;
- the cause: the maker still kills git at a fixed limit that is too short on Windows.

**Not verified:** whether the run that saw symptom 1 used a maker build that already had
`BO-4300d-2-iv`. The 1,302 ref locks were seen on the same day the fix merged; the deployed copy
has it now.

**The "reference already exists" text may have another cause.** The same message, for the same
number of refs (about 155), was seen in the main checkout, where the maker kills no git command;
there a separate `git remote prune origin` and then a plain fetch cleared it. See
`KI-BO-20261223-fetch-prune-fails-reference-already-exists`. The lock files in this workspace are
observed; that they alone caused the fetch failures is not proven.

## Workaround used

Confirm that no git process is running, delete the stale lock files, then clear the workspace
through the maker and request it again.

## Detection

```bash
find <workspace>/.git -name "*.lock" | wc -l
git -C <workspace> status --porcelain --untracked-files=all | head
```

Lock files with no git process running, or many untracked files in a workspace whose marker says
`state: creating`, after an earlier request ran past the maker's time limit.

## Fix direction (not decided)

- Fix the cause first: longer or configurable time limits for the long git steps.
- On the half-made path, also remove a stale `.git/index.lock` and, since a half-made workspace
  holds no work, reset the tree (`git clean` of untracked files) before checking out again; or
  discard and re-clone a half-made workspace whose checkout was killed.
- Report a timed-out git step as a timeout, so the next request knows debris may be present.
