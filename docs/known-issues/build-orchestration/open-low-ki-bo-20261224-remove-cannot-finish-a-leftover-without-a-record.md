---
title: "KI-BO-20261224-remove-cannot-finish-a-leftover-without-a-record — once a leftover folder has lost its workspace record, the maker's remove answers NOT_FOUND, although its own refusal said that asking again finishes the clearing"
description: "medium — worktree_remove_half.py half_state derives the project from --repo-root or from the workspace record. A clearing deletes the record before the folder itself, so when only the folder is still locked, the advised repeat finds no record, no project, and answers NOT_FOUND; the same request with --repo-root works. A folder left by a clone that failed at strip-local-refs is refused even with --repo-root, because its FETCH_HEAD names the main checkout's local path and names_project compares it with the hub address only."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/how-to/clear-a-workspace.md
  - docs/known-issues/build-orchestration/open-medium-ki-bo-20261030-maker-cannot-remove-a-half-removed-workspace.md
---

# KI-BO-20261224-remove-cannot-finish-a-leftover-without-a-record — the maker cannot finish clearing a folder that has lost its record

> Filed 2026-12-24. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. No work is lost, and every refusal is loud. But the maker's own advice
  ("make the same request again and it finishes") fails in case A, and case B has no way out
  through the maker at all. That leads to a delete by hand, which the one-maker rule forbids.
- **Status:** open, no AC. `BO-4300e-2-ix` to `-xii` made a stopped clearing resumable while the
  record or an identifiable repository is still there. These two cases fall outside that.
- **Occurrences:** 2 on Windows 11: case A on 2026-12-24 (`feature/approve-graph-access-acs`),
  case B on 2026-12-23 (`feature/approve-km-400g-5`). Both were reproduced on 2026-12-24.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `03769f428`; the deployed copies have the same content):
  - `templates/scripts/worktree_remove_half.py`: `project_and_root` returns `(None, None)` when
    there is neither `--repo-root` nor a record; `half_state` then returns `None`, and
    `names_project` compares leftover addresses with the hub address only.
  - `templates/scripts/worktree_remove.py`: `cmd_remove` answers `NOT_FOUND` when `half_state`
    and `_own_workspace` both return `None`.

## Case A: an empty folder is left after a clearing

1. `remove --kind feature --slug <slug> --discard-token <token>` deleted everything in the
   workspace. Only the folder itself stayed, held by another process (`WinError 32`, most likely
   a shell whose current directory it was). The answer was `PROCESS_HOLDS_FILES`: "make the same
   request again and it finishes".
2. After the hold was gone, the repeat answered `NOT_FOUND`, "This project has no workspace at …".

The clearing deletes content, repository and record, in that order, and the folder last. When only
the folder is left, the record that would name the project is already gone. With `--kind` and
`--slug`, `target_path` does resolve the project to find the folder, but `half_state` does not use
that result.

## Case B: a clone that failed early is left behind

1. `ensure` cloned from the main checkout and refused `GIT_FAILED` at step `strip-local-refs`:
   `cannot lock ref 'refs/tags/v9.11.2'`. `discard_new_clone` could not delete the new clone
   ("could not delete .git/FETCH_HEAD").
2. Left over: `.git/FETCH_HEAD` and an empty `.git/refs/tags`, with no record and no `HEAD`.
3. Every later `ensure` for that slug answers `OCCUPIED` (`other-project`), and every `remove`
   answers `NOT_FOUND`, with or without `--repo-root`.

The clone's `FETCH_HEAD` names the main checkout's local path (`… of C:\…\leafcutter-ai`), not the
hub, so `names_project` is false and the folder counts as `foreign`.

## Reproduction

Use a slug that does not exist yet.

- **A:** make an empty folder `<landing>/feature/<slug>`, then run
  `worktree.py remove --kind feature --slug <slug>`: `NOT_FOUND`. The same command with
  `--repo-root <main checkout>` answers `ok` and removes the folder.
- **B:** make `<landing>/feature/<slug>/.git/FETCH_HEAD` with one line whose address is the main
  checkout's local path. `remove` answers `NOT_FOUND`, also with `--repo-root`.

## Workaround

- **A:** repeat the request with `--repo-root <main checkout>`.
- **B:** none through the maker. Check that the folder holds nothing but the Git leftovers named
  above, get the user's agreement, and delete it by hand. For new work, use another slug.

## Fix direction (not decided)

- Pass the project that `target_path` already resolved on to `half_state`, so the repeat works as
  the message says. With `--path`, derive it from the landing place.
- In `names_project`, also accept the project's own main checkout as an address, since the maker
  clones from there.
- Write the record before the clone's first step that can fail, so a failed creation leaves a
  folder the maker recognises.
