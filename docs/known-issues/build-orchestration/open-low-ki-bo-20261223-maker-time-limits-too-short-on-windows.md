---
title: "KI-BO-20261223-maker-time-limits-too-short-on-windows — the workspace maker gives every git command 60 s and the bootstrap build 300 s, and on Windows a pruned fetch, the first full checkout of a fresh clone and the bootstrap build all ran past those limits"
description: "medium — worktree_git.py sets _GIT_TIMEOUT_SECONDS = 60 (:54) as run_git's default (:102), and worktree_readiness.py runs the bootstrap build with timeout=300 (:81). On 2026-12-23, during fast-lane runs DK-700f-5 and DK-700d-3-ii on Windows, git fetch --prune took about 54-71 s, so ensure refused FETCH_FAILED; the first full checkout of a fresh clone ran past 60 s, so ensure refused GIT_FAILED at checkout; and the bootstrap build of a fresh scratch workspace ran past 300 s, so ensure refused BOOTSTRAP_FAILED. Both limits are fixed in code, with no setting or environment override, and a killed git command leaves debris that breaks later runs (KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures)."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-31'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/how-to/get-a-workspace.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures.md
---

# KI-BO-20261223-maker-time-limits-too-short-on-windows — the maker's fixed git and build time limits are too short on Windows

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Each refusal is loud and names its step, and nothing wrong is made. But
  on this machine no fresh workspace could be made without editing the deployed maker, and a git
  command killed at the limit leaves debris that makes every later request fail too (filed as
  `KI-BO-20261223-killed-git-step-leaves-debris-that-breaks-later-ensures`).
- **Status:** open for the limits themselves, no AC; the message is fixed by `BO-4300c-2-iii`.
- **Occurrences:** 3 kinds of refusal on 2026-12-23, Windows, during the fast-lane runs
  `DK-700f-5` and `DK-700d-3-ii`:
  - `git fetch --prune` took about 54-71 s; `ensure` refused `FETCH_FAILED`.
  - the first full checkout of a fresh clone ran past 60 s; `ensure` refused `GIT_FAILED` at step
    `checkout`.
  - the bootstrap build of a fresh scratch workspace ran past 300 s; `ensure` refused
    `BOOTSTRAP_FAILED`.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-31 (continuing build run `gr-build-65588715`: the
  install build was stopped at 300 s with the processor at full load; `BOOTSTRAP_FAILED`)
- **Partly fixed 2026-12-31** (`BO-4300c-2-iii`): the answer now names the stopped step and its limit.
  The limits themselves are unchanged, so the refusals below still happen.
- **Where** (`origin/main` `6130ee68f`; the deployed copies under `.leafcutter/scripts/` are
  byte-identical to these sources):
  - `templates/scripts/worktree_git.py:54`: `_GIT_TIMEOUT_SECONDS = 60`. It is the default
    `timeout` of `run_git` (`:102`), and no maker git call passes another value. A timeout raises
    `subprocess.TimeoutExpired`, which `:141-143` turns into a synthetic exit 1. The caller cannot
    tell it from a real git failure.
  - `templates/scripts/worktree_ensure_steps.py:173-181`, `_fetch`: one `fetch --no-write-fetch-head`
    under that limit. A timeout comes back as `FETCH_FAILED` ("check that it is reachable"), which
    points at the network, not at the limit. `sync_with_hub` runs `fetch --prune origin` (`:217`).
  - `templates/scripts/worktree_ensure_steps.py:271`, `build_line`:
    `checkout --no-track -B <branch> <sha>` under the same 60 s. This is the first checkout of the
    whole tree into the `--no-checkout` clone, so it writes every file.
  - `templates/scripts/worktree_readiness.py:81`, `run_install_build`: the bootstrap build runs
    with `timeout=300`. A timeout is caught at `:84` and answered `BOOTSTRAP_FAILED` with
    "could not launch the build", which does not say it ran out of time.
  - Neither limit can be changed from outside: no `skills_config.json` key, no argument, no
    environment variable.

## Symptom

`worktree.py ensure` answers `FETCH_FAILED` (step `fetch-hub`), `GIT_FAILED` (step `checkout`)
or `BOOTSTRAP_FAILED` for a hub that is reachable and a build that succeeds when given more time.

## Workaround used

The constants in the deployed copies were raised for the duration of the run (the build limit to
900 s once), then put back. The deployed copies read 60 and 300 again at the time of filing.

## Detection

Time the step by hand in the same clone (`time git fetch --prune origin`). A duration near or
above 60 s for a git step, or 300 s for the build, together with a `FETCH_FAILED`, `GIT_FAILED`
at checkout or `BOOTSTRAP_FAILED` answer, is this issue.

## Fix direction (not decided)

- Give the long git steps (pruned fetch, first checkout) their own, larger limit, or make the
  limits settings with the current values as defaults.
- Done (`BO-4300c-2-iii`): say in the answer that the step ran out of time, with the limit, instead of
  "check that it is reachable" or "could not launch the build".
- Before killing git, consider what it leaves behind: see the related debris entry.

**Not verified:** the exact durations of the checkout and the build were not measured beyond
"past the limit"; the figures above are the ones observed during the runs.
