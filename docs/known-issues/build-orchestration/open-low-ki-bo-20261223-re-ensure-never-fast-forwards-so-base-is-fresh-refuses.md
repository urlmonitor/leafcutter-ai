---
title: "KI-BO-20261223-re-ensure-never-fast-forwards-so-base-is-fresh-refuses — asking the maker again for an existing workspace never moves its branch, but base_is_fresh is a refusing check, so a re-ensure can refuse on a base that only a by-hand fast-forward fixes"
description: "medium — on a re-ensure of an existing workspace (worktree.py:176-204, _resume_workspace) the maker fetches origin main for a ready workspace (:195) but never moves HEAD; build_line, the only place that checks out a branch, runs only for a workspace not yet checked out. base_is_fresh is in _STRUCTURAL (worktree_readiness.py:352), so prove_ready refuses when it is false (:415-416). It requires HEAD == origin/main for a new line (:329) and HEAD to contain origin/<branch> for a resumed one (:324-327). On 2026-12-23 (Windows, fast-lane runs DK-700f-5 and DK-700d-3-ii) a re-ensure failed base_is_fresh; git merge --ff-only origin/main in the workspace, then a re-ensure, passed."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260909-worktrees-go-stale-within-minutes.md
---

# KI-BO-20261223-re-ensure-never-fast-forwards-so-base-is-fresh-refuses — a re-ensure refuses on a stale base it will not fix

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The refusal is loud and a one-line fast-forward clears it. But the caller
  asked the maker for a usable workspace and got a refusal on a condition the maker could have
  resolved safely itself (a fast-forward loses nothing), so every caller has to know the by-hand
  step.
- **Status:** open, no AC.
- **Occurrences:** 1 on 2026-12-23, Windows, during the fast-lane runs `DK-700f-5` and
  `DK-700d-3-ii`.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`; deployed copies identical):
  - `templates/scripts/worktree.py:176-204`, `_resume_workspace`. For a ready workspace it fetches
    the hub's main (`refresh_main`, `:195`), reads the branch and base off the workspace
    (`head_state`, `:198`) and goes straight to install and proof (`:203-204`). No step moves HEAD.
    A half-made workspace that is already checked out takes the same path with no fetch.
  - `templates/scripts/worktree_ensure_steps.py:253-276`, `build_line`: the only place a branch is
    checked out; reached only through `_checkout_line` for a workspace not yet checked out
    (`worktree.py:188-192`).
  - `templates/scripts/worktree_readiness.py:322-329`, `compute_checks`: a `resumed` line is fresh
    when HEAD contains `origin/<branch>` (or `origin/<branch>` does not exist); a `new` line only
    when HEAD **equals** `origin/main`. On a re-ensure `base_ref` is `None` (`worktree.py:109`,
    `:129`), so these refs are read as they are now.
  - `templates/scripts/worktree_readiness.py:352` puts `base_is_fresh` in `_STRUCTURAL`, and
    `prove_ready` (`:412-416`) refuses on any false structural check.
  - The readiness docstring (`:317-319`) says the maker never resets or rebases a resumed line.
    That is right for work it could lose. A fast-forward loses nothing, and it is not done either.

## Symptom

`worktree.py ensure` for an existing workspace refuses with `base_is_fresh: false` among the
failed checks. Running `git merge --ff-only origin/main` in the workspace and asking again gives
`status: ok`.

**Not verified:** which branch of `compute_checks` failed (a `new` line whose HEAD was behind
`origin/main`, or a `resumed` line behind `origin/<branch>`), and what moved the ref past HEAD.
The workaround moving HEAD to `origin/main` fits the `new` line case.

## Workaround used

`git merge --ff-only origin/main` in the workspace, then `ensure` again.

## Detection

A re-ensure refusal whose failed checks include `base_is_fresh`, where
`git merge-base --is-ancestor HEAD origin/main` succeeds in the workspace (HEAD is strictly
behind, so a fast-forward is possible).

## Fix direction (not decided)

- On a re-ensure, when the tree is clean and HEAD is an ancestor of the ref the check compares
  against, fast-forward to it before the proof (`merge --ff-only`), and say so in the answer.
- Otherwise refuse with a message that names the by-hand step, instead of only the check name.
- Consider whether a `new` line should require HEAD to contain `origin/main` rather than equal
  it, as the `resumed` branch already does.
