---
title: "KI-BO-20261222-ensure-consumes-an-in-progress-merge — worktree.py ensure re-readies an existing workspace without looking for MERGE_HEAD; its set-aside and commit canaries commit and reset --hard, so a merge a person left in progress (resolved or not) is no longer in progress afterwards"
description: "medium — found by reading on 2026-12-22 while planning BO-4500d-6. Nothing in the maker checks for MERGE_HEAD. The re-ready path sets tracked changes aside to HEAD and runs commit canaries that git commit and then reset --hard to the old HEAD. A commit with MERGE_HEAD present consumes the merge state. A plain /finalize-feature re-run goes through ensure, so once finalize's Step 2 leaves a conflicted merge for a person (BO-4500d-6-i), a bare re-run would drop that merge."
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
  - docs/known-issues/README.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261214-ensure-builds-the-install-from-head-not-the-work.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500d-6-i.yaml
  - docs/how-to/get-a-workspace.md
---

# KI-BO-20261222-ensure-consumes-an-in-progress-merge — asking the maker again drops a merge left for a person

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).

- **Severity:** medium. Not reproduced; found by reading. Today no route leaves a merge in
  progress on purpose (finalize Step 3.5 aborts one), so the exposure is a person who asks the
  maker again in the middle of a merge. It becomes a real route path when BO-4500d-6-i is built:
  finalize Step 2 then halts on a conflict and leaves the merge for a person.
- **Status:** open, no AC. BO-4500d-6-i works around it: its halt names the workspace and the
  re-run invocation that hands that workspace in (read-only `verify`), not a bare re-run.
- **Occurrences:** 0 observed.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** cited on the `ac/bo-4500d-6-routes-call-catch-up` branch (main `c2467c5ac` plus
  PR #1535):
  - `templates/scripts/worktree.py:127`: for a workspace that is not `created`, `prove_ready`
    runs inside `work_set_aside`.
  - `templates/scripts/worktree_ensure_state.py:349-376` (`work_set_aside`): `git reset -q HEAD
    --` and `git checkout HEAD --` on every changed tracked file, then writes them back.
  - `templates/scripts/worktree_canaries.py:169-176, 205-207, 228-239`: the commit canaries run
    `git commit` and then `git reset -q --hard <head>`.
  - No file under `templates/scripts/worktree*.py` mentions `MERGE_HEAD`.
  - `templates/workflows-js/finalize-feature.js:482`: a plain re-run gets its workspace from
    ensure. Only a handed-in `worktree_path` goes through the read-only `verify`
    (`templates/workflows-js/_shared/workspace-answer.js:327-338`).

## Symptom (expected, from the code)

1. A workspace has a merge in progress (MERGE_HEAD present), with or without the conflicts
   resolved and staged.
2. `worktree.py ensure` for that workspace answers as for any re-ready.
3. Afterwards MERGE_HEAD is gone. The resolution may be back in the working tree, but no merge is
   in progress, so the next commit is a single-parent commit and the catch-up step cannot record
   it as its merge.

## Workaround

Do not ask the maker again while a merge is in progress. Finish the merge (commit it through the
commit step, listing every staged path) first, or hand the workspace in by location
(`worktree_path`) so the read-only `verify` is used.

## Fix direction

Have ensure refuse a workspace with MERGE_HEAD (or any in-progress git operation:
CHERRY_PICK_HEAD, REVERT_HEAD, rebase directories), naming the operation and the workspace,
instead of re-readying it.

**Pattern:** a "safe to ask again" operation that is only safe on a tree with no git operation in
progress.
