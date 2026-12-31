---
title: "KI-BO-20261223-fetch-prune-fails-reference-already-exists — in the main checkout, git fetch --prune origin failed on about 155 refs with 'reference already exists', while git remote prune origin followed by a plain fetch worked in 5 s; cause not established"
description: "medium — on 2026-12-23 (Windows, git 2.52.0.windows.1) git fetch --prune origin in the main checkout failed on about 155 refs with 'fetching ref ... failed: reference already exists'. Running git remote prune origin and then git fetch origin separately worked, in 5 s. The same message for the same number of refs was seen in a workspace clone that held 1,302 stale ref lock files (KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures), but the evidence here does not fit lock debris well: the maker kills no git command in the main checkout, no ref lock file was found there at filing time, and a separate prune would have met the same locks. The workspace maker runs exactly this pruned fetch (worktree_ensure_steps.py:217)."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-24'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260909-worktrees-go-stale-within-minutes.md
---

# KI-BO-20261223-fetch-prune-fails-reference-already-exists — a pruned fetch fails on about 155 refs; prune and fetch done separately work

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The failure is loud and a two-command workaround takes seconds. But a
  pruned fetch is what the runbooks recommend for an up-to-date `origin/main`
  (`KI-BO-20260909-worktrees-go-stale-within-minutes`) and what the workspace maker runs, so while
  it fails, `origin/main` stays stale or the maker refuses `FETCH_FAILED`.
- **Status:** open, no AC. Likely cause found 2026-12-24: the editor's automatic git fetch running at the
  same time in the same repository (see "Finding 2026-12-24" below). Not reproduced on purpose.
- **Occurrences:** 1 in the main checkout on 2026-12-23 (Windows, git `2.52.0.windows.1`), during
  the fast-lane runs `DK-700f-5` and `DK-700d-3-ii`. Possibly the same failure as symptom 1 of
  `KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures` (same message, same
  count of about 155 refs).
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-24
- **Where:** in git itself, or in the state of the repository's refs; not in package code. The
  package runs the same command in the workspace maker:
  `templates/scripts/worktree_ensure_steps.py:217` (`sync_with_hub`:
  `fetch --prune origin`, through `_fetch` at `:173`).

## Symptom

```text
git fetch --prune origin
... fetching ref <ref> failed: reference already exists     (about 155 refs)
```

Then, in the same checkout:

```text
git remote prune origin     # ok
git fetch origin            # ok, about 5 s
```

## Is it the lock debris of the maker?

The evidence does not fit well:

- The maker never runs a fetch in the main checkout; it clones from it. No killed git command is
  known there.
- At filing time `.git/refs` in the main checkout held no `*.lock` file. That was after the
  workaround, so it does not rule out locks at the time.
- `git remote prune origin` deletes refs and would have to lock the same refs; it succeeded, and
  so did the plain fetch after it. Stale locks would be expected to fail both.

What fits better is a conflict between the refs the prune deletes and the refs the fetch creates
in one ref update, which disappears when the prune runs first. That is a hypothesis from the
workaround, **not verified**: which 155 refs failed, and whether they differ from live refs only
by case or by a path prefix, was not recorded.

## Finding 2026-12-24: a concurrent editor fetch

On 2026-12-24 the same message came back four times in a row while the workspace maker made one
new workspace clone, and this time the evidence pointed at a second git process:

- The fresh clone's own pruned fetch failed with `fetching ref refs/tags/v9.x.y failed: reference
  already exists` on tags, and left 474 ref `*.lock` files behind.
- The next attempt failed on `cannot lock ref 'refs/tags/v9.11.2' ... File exists. Another git
  process seems to be running in this repository`.
- `.git/FETCH_HEAD` in the new clone was held open by another process and could not be deleted.
  The maker fetches with `--no-write-fetch-head`, so that file was written by someone else.
- About a dozen `git.exe fetch` processes, several started as `C:\Program Files\Git\cmd\git.exe
  fetch` (the editor's form), were running at the time.
- The editor (Antigravity, a VS Code fork) had `"git.autofetch": true` in its user settings and
  watches every repository under the workspace folder, which contains
  `leafcutter-ai-worktrees/`, so it starts fetching each new clone seconds after it appears.

After `C:\Users\Hendrik\Code\leafcutter\.vscode\settings.json` set `"git.autofetch": false`
for that workspace only, no later attempt hit a lock error or `reference already exists`: two
more clones were made, and in both the fetch and checkout went through. The failures left that day
were plain time limits on a loaded machine (a clone over 60 s, an install build over 900 s), not
collisions.

This fits the earlier observation better than lock debris: two fetches updating the same refs at
the same time produce exactly `reference already exists` and stale locks, and running prune and
fetch by hand later works because the editor's fetch has finished by then. It also explains the
lock debris of `KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures` without a
killed git step. Not verified by reproducing it on purpose.

**Workaround:** turn off the editor's automatic fetch for the workspace folder that holds the
workspaces (`"git.autofetch": false` in that folder's `.vscode/settings.json`), or exclude the
workspaces folder from the editor's repository scan.

## Detection

A `git fetch --prune` that reports `reference already exists` for many refs, where
`git remote prune origin` followed by `git fetch origin` succeeds.

## Workaround

`git remote prune origin`, then `git fetch origin`.

## Fix direction (not decided)

- Have the maker check for, or keep out, another git process in a clone it is still making (for
  example, by building the clone in a folder the editor does not watch and moving it into place).

- Next time, record the failing ref names and `git for-each-ref refs/remotes/origin` before the
  workaround, to find the cause.
- If the cause is confirmed in git, let the maker fall back to prune-then-fetch when a pruned
  fetch fails with this message.
