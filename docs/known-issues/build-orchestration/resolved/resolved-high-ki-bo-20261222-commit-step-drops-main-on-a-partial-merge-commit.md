---
title: "KI-BO-20261222-commit-step-drops-main-on-a-partial-merge-commit — during an in-progress merge, commit_changes.py builds a private index from HEAD plus only the listed paths and runs git commit, which sees MERGE_HEAD and records a two-parent merge commit whose tree lacks every unlisted file main brought in; the answer is committed and the merge looks finished"
description: "high — occurred 2026-12-21 on fastlane/bo-4500d (commit 55a64b67a, never pushed, rewound by the user). Merging origin/main and committing it through the shared commit step with only the conflict-resolved paths listed produced a merge commit whose parents claim main is merged while its tree carries HEAD's version of everything else; a later merge from main would then treat main's changes as already merged and drop them for good."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-25'
components:
  - build_orchestration
  - git_vcs_operations
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/reference/shared-commit-step.md
  - docs/reference/sync-with-main-step.md
---

# KI-BO-20261222-commit-step-drops-main-on-a-partial-merge-commit — a merge committed through the commit step keeps only the listed paths

> Filed 2026-12-22. Index: [build-orchestration.md](../../build-orchestration.md).

- **Severity:** high. Main's content is lost silently and the loss is made permanent by the
  merge parents: git now believes main is merged, so the next catch-up brings nothing back.
  The step answers `committed`, and nothing in the answer says a merge was recorded.
- **Status:** **RESOLVED 2026-12-25** by `BO-4500a-6` and `BO-4500a-6-i` to `-v`: while a merge,
  cherry-pick or revert is in progress, the step refuses a call that leaves out a file the operation
  brought in and names the missing files. Covered by `unit_tests/scripts/commit_during_operation/`.
  Limits: `docs/reference/shared-commit-step.md`, "Limits During an Operation".
  Original line, preserved: open, no AC.
- **Occurrences:** 1, 2026-12-21, `fastlane/bo-4500d`, commit `55a64b67a` (merge of origin/main
  `d857edf7c`). Found before push by `git diff origin/main --numstat`; the user rewound the
  branch and the merge was redone listing every staged path (`6888f5d89`).
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** on `origin/main` `65c57796e`:
  - `templates/scripts/commit_changes.py:11-17` (module docstring): the commit is built in a
    private index seeded from HEAD, the named paths are the only entries added, and checks
    run through `git commit` against that index.
  - `templates/scripts/commit_changes.py:266-275` (`_run_commit`): plain `git commit -q
    --cleanup=verbatim -F <msg>`. With MERGE_HEAD present in the repository, git records the
    commit with HEAD and MERGE_HEAD as parents, whatever the private index holds.
  - No file named `commit_*.py` under `templates/scripts/` mentions `MERGE_HEAD`; the step
    neither refuses an in-progress merge nor checks that every merge-staged path is listed.

## Symptom

1. `git merge --no-commit origin/main` stages main's changes in the shared index; a person
   resolves the conflicts.
2. The commit step is called with only the resolved paths (the natural reading of "commit
   exactly the files you name").
3. Answer: `status: committed`. `git log -1 --format=%P` shows two parents. `git diff
   origin/main HEAD --numstat` shows deletions in every file main changed that was not listed.

## Workaround

During a merge, list every path from `git diff --cached --name-only --no-renames HEAD`, then
audit with `git fetch origin main` and `git diff origin/main HEAD --numstat` before pushing.
The shared catch-up step (`sync_with_main.py`, BO-4500d) records its own merge commit and
audits it, so a catch-up through that step does not hit this.

## Fix direction

When MERGE_HEAD (or CHERRY_PICK_HEAD / REVERT_HEAD) exists, either refuse with a reason code
naming the operation, or require the listed paths to cover every path staged by the merge and
refuse naming the missing ones.

**Pattern:** a private index that is safe for an ordinary commit, combined with repository
state (MERGE_HEAD) that the private index does not carry.
