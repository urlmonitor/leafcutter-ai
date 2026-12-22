---
title: "How to Catch Up with the Shared Line"
description: "Bring a feature branch up to date with origin's main from the command line before pushing, and know the next action for each of the six answers the catch-up step gives."
type: how-to
status: active
created: 2026-12-21
last_updated: 2026-12-21
components:
  - build_orchestration
  - git_vcs_operations
related_docs:
  - docs/reference/sync-with-main-step.md
  - docs/how-to/get-a-workspace.md
---

# How to Catch Up with the Shared Line

Bring your feature branch up to date with the shared line (origin's main) by running the catch-up step once, then act on its one answer, so that what you push contains everything main has.

## Prerequisites

- A workspace on a feature branch, not on main (see [How to get a workspace](get-a-workspace.md)).
- A clean working tree: commit or set aside your edits first. A dirty tree is refused.
- The install has the step at `scripts/sync_with_main.py`.
- The codes and answer keys are listed on the reference page, [Sync-with-main step](../reference/sync-with-main-step.md). This guide links there instead of repeating them.

## Steps

### Step 1 — Run the catch-up step

```bash
python scripts/sync_with_main.py --workspace <path-to-workspace>
```

Replace `<path-to-workspace>` with the workspace's root directory. The step fetches origin's main, merges it into your branch, checks that the merge lost nothing of main's, and runs the workspace's commit checks on the result.

### Step 2 — Read the answer

Standard output is exactly one JSON object. Read its `status` first. If `status` is not `up_to_date` or `merged`, read `reason_code` and `reason` as well. The exit code is 0 only for `up_to_date` and `merged`, and 1 for every other answer.

### Step 3 — Act on the status

The step never retries anything, and neither should you without reading the reason. Find your `status` below. What each status did to the branch and the tree is on the reference page: [`up_to_date`](../reference/sync-with-main-step.md#up_to_date), [`merged`](../reference/sync-with-main-step.md#merged), [`conflict`](../reference/sync-with-main-step.md#conflict), [`deletions_found`](../reference/sync-with-main-step.md#deletions_found), [`hook_failed`](../reference/sync-with-main-step.md#hook_failed), [`refused`](../reference/sync-with-main-step.md#refused). Do not run `git restore` on a path while a merge is in progress (see [the warning](#warning-git-restore-in-the-middle-of-a-merge)).

#### `up_to_date`

Your branch already contained the shared line. Nothing was changed. Push.

#### `merged`

The merge was clean, the audit found nothing of main's missing, and the checks passed. The merge commit is recorded. Push.

#### `conflict`

The merge is left in progress and `conflicted_files` names the files that conflict.

1. Resolve each named file, or hand them to the conflict resolver.
2. Stage the resolved files with `git add`.
3. Run the same command from Step 1 again.

To keep one side of a file, use `git checkout --ours <path>` or `git checkout --theirs <path>`, never `git restore`.

#### `deletions_found`

The audit found lines of the shared line that are missing from the result. `deleted_shared_content` names each path and how many lines. Which action applies depends on whether a merge is in progress: check `merge_in_progress` in the answer.

- **A merge is in progress** (`merge_in_progress` is `true`). Restore the named lines of the shared line in the merge, stage them, and run the command again.
- **No merge is in progress** (`merge_in_progress` is `false`; the branch already contained the shared line). Restore the named lines in an ordinary commit of your branch, then run the command again.

To remove those lines on purpose, restore them first so the catch-up completes. Then remove them in an ordinary commit of your branch.

If the lines are missing because a check failed on the shared line's own content and you fixed that content inside the merge, see [Troubleshooting](#troubleshooting) item 1.

#### `hook_failed`

A commit check refused the merge commit. `hook_name`, `failing_files` and `hook_output` name the failure. The merge is left in progress.

1. Fix the failure by changing only your branch's own files or files your branch added. Do not edit content that came from the shared line (see [Troubleshooting](#troubleshooting) item 1).
2. Stage the fix.
3. Run the command from Step 1 again.

#### `refused`

Nothing was merged. Act on `reason`. Its `reason_code` family tells you who acts:

- [`policy_` codes](../reference/sync-with-main-step.md#policy_-status-refused): the request or the workspace is wrong (for example, you are on main, the tree is dirty, or you passed an option the step does not know). Fix that, then run the command again.
- [`step_` codes](../reference/sync-with-main-step.md#step_-status-refused): the step could not finish (for example, the fetch failed). Remove the cause, then run the command again yourself. The step does not retry.

Every code and its family is listed on the [reference page](../reference/sync-with-main-step.md).

### Step 4 — Rebuild when the check sources changed

When `check_sources_changed` in the answer is not empty, the merge brought in files that define the workspace's commit checks. Ask the workspace maker to rebuild the workspace, as described in [How to get a workspace](get-a-workspace.md). The catch-up step rebuilds nothing.

## Verification

Run the command from Step 1 again after you have pushed or resolved everything.

```bash
python scripts/sync_with_main.py --workspace <path-to-workspace>
```

Expected output: one JSON object whose `status` is `up_to_date`, with exit code 0.

If it shows anything else, find that status in Step 3, or see [Troubleshooting](#troubleshooting).

## Troubleshooting

1. **A check fails on the shared line's own content.** The failing file is in your branch only because main brought it in, so fixing it inside the merge changes main's content and ends in `deletions_found`. Give up the merge yourself (item 2), land the fix on the shared line first, then run the catch-up again.
2. **You want to give up a merge the step left in progress.** That is your decision; the step never abandons a merge. Run `git merge --abort`. Your branch returns to where it was before the call. Run the step again when you are ready.
3. **A path went missing from the shared line's side after a mid-merge `git restore`.** See the warning below, then restore the lines as described under `deletions_found`.

## Warning: git restore in the middle of a merge

Running `git restore` on a path while a merge is in progress throws away the shared line's side of that path. During a merge, `HEAD` is still the commit from before the merge, so `git restore` takes the path's content from there and silently reverts what main brought in. On 2026-09-07 this was run mid-merge on `docs/agents/cards/`, and a file went from 43 lines to 1.

To drop one side of a path in the middle of a merge, use `git checkout --ours <path>` or `git checkout --theirs <path>`.

## See Also

- [Sync-with-main step reference](../reference/sync-with-main-step.md) — statuses, reason codes and answer keys.
- [How to get a workspace](get-a-workspace.md) — the workspace maker, which rebuilds a workspace.
- [Documentation Index](../INDEX.md)
