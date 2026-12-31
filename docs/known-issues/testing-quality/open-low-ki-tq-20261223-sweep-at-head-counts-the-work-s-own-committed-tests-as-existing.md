---
title: "KI-TQ-20261223-sweep-at-head-counts-the-work-s-own-committed-tests-as-existing — the wrong-version gate's sweep measures against --base-ref HEAD, so tests the same work committed earlier count as existing tests it is now editing; the work's real base (the origin/main commit it branched from) passed"
description: "medium — fast-lane-ship.js:1730 passes --base-ref HEAD to the wrong-version gate, which is also the gate's own default (wrong_version_gate.py:47, :95, :98). consumer_sweep.py:228 treats every changed test file whose status against the base is not 'A' as an existing test being edited. When the work committed its new tests in an earlier commit, they exist at HEAD, so later edits to them are swept as edits to existing tests: they need a sweep list and are re-run at the base. On 2026-12-23 (fast-lane runs DK-700f-5 and DK-700d-3-ii, Windows) the gate failed this way; run with the work's real base it passed. Related to, but not the same defect as, KI-TQ-20261024-sweep-list-recorded-against-head."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/known-issues/testing-quality.md
  - docs/known-issues/testing-quality/open-low-ki-tq-20261024-sweep-list-recorded-against-head.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files.md
---

# KI-TQ-20261223-sweep-at-head-counts-the-work-s-own-committed-tests-as-existing — the sweep's base is HEAD, not the work's base

> Filed 2026-12-23. Index: [testing-quality.md](../testing-quality.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The gate fails closed: nothing weak passes. But a correct piece of work is
  stopped at the sweep for tests it wrote itself, and the only way on is to rerun the gate by
  hand with a different base.
- **Status:** open, no AC.
- **Occurrences:** 1 on 2026-12-23, Windows, during the fast-lane runs `DK-700f-5` and
  `DK-700d-3-ii`. Which of the two runs it was is not recorded here.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`):
  - `templates/workflows-js/fast-lane-ship.js:1730`:
    ``wvFlags = `--ac-root ${acStoreRoot} --test-root ${worktreePath} --base-ref HEAD` ``, used
    by the wrong-version `list` and `finish` commands (`:1749`, `:1761`).
  - `scripts/build_orchestration/wrong_version_gate.py:47` (`--base-ref` default `HEAD`), `:95`
    (the sweep check gets `args.base_ref or "HEAD"`) and `:98` (the runner gets the same base).
  - `scripts/build_orchestration/consumer_sweep.py:223-229`, `_gather`: the changed files are read
    against the base, and `:228` keeps every test file whose status is not `A` (added) as an
    existing test being edited.
  - `scripts/build_orchestration/_cs_runs.py:162-168`: such files are also run at the base, in an
    export of the base commit.

## Symptom

`wrong_version_gate.py finish` stops at step `sweep` and names, as edited existing tests, test
files the same work created and committed earlier on its branch. The same gate with
`--base-ref <the origin/main commit the work branched from>` passed.

## Mechanism

With `--base-ref HEAD`, "existing" means "present at the last commit". That equals "existed
before this work" only while all of the work is uncommitted. Once the work commits its tests (the
fast lane's own phases, a recovery commit, or a by-hand commit between phases), any later edit to
those tests is judged as an edit to an existing test: it needs a sweep list entry, and the file
is re-run at HEAD as the base side.

## How it relates to KI-TQ-20261024

`KI-TQ-20261024-sweep-list-recorded-against-head` is about a sweep **list** recorded at one base
being dropped when the check runs at another base. This entry is about the check's base itself
being wrong while record and check agree on HEAD. Both come from naming `HEAD` where the work's
base is meant, and one fix (pass the work's base to record and check) would close both, so they
are filed side by side rather than merged.

It may also have fed `KI-BO-20261030`, symptom 2 (the sweep's base run timing out on a slow test
file): a new test file wrongly swept as existing is re-run at the base. **Not verified** for the
2026-12-23 runs.

## Detection

A sweep stop whose `unlisted` or base-run items name test files that
`git log --diff-filter=A <work base>..HEAD -- <file>` shows were added by this work.

## Workaround used

Rerun `wrong_version_gate.py finish` with `--base-ref` set to the origin/main commit the work
branched from (`git merge-base HEAD origin/main` before any merge of main).

## Fix direction (not decided)

- Have the routes pass the work's base (the commit the line was started from, which the
  workspace maker records as `base_commit`) instead of `HEAD`, to `list`, `finish` and the test
  writer's `consumer_sweep.py record`.
- Drop the `HEAD` default from the gate, or refuse when no base is given, so a route cannot fall
  back to it silently.
