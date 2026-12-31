---
title: "KI-BO-20261222-fix-undone-at-head-misses-behaviour-built-earlier-on-the-branch — the fast lane runs the wrong-version gate with --base-ref HEAD, so \"the fix undone\" puts back only this run's uncommitted code; when an earlier AC on the branch already built the behaviour, undoing this run's diff leaves it in place, every test passes, and the gate stops on a false survivor"
description: "medium — fast-lane-ship.js:1730 hard-codes --base-ref HEAD for the wrong-version list and finish steps. prepare_fix_undone (_wvr_scope.py:434-466) restores every changed non-test file to its content at the base ref, using git diff <base_ref> against the working tree (:379-389). With HEAD as base, behaviour committed by an earlier AC of the same branch is not undone, so the in-scope tests still pass under 'the fix undone' and _wvr_verdict.py:133-134 records a blocking survivor. Seen on TQ-700d-1 and TQ-700e-1 (gate passed only with --base-ref f79d1dc4c, the commit before the feature), and on TQ-700a-2 (no new code; finished with the same base by hand)."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20260826-1332.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261222-a-halt-releases-the-whole-build-set.md
---

# KI-BO-20261222-fix-undone-at-head-misses-behaviour-built-earlier-on-the-branch — "the fix undone" is measured against HEAD, not against where the behaviour began

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The gate stops (fails closed) on sound tests, after all other work is done.
  It only happens on a branch where several ACs are built one after another and one AC's behaviour
  is already present before its own diff, which is the normal shape when an L2 is built before
  its L3 children, or when a prerequisite is pulled into an earlier run's set.
- **Status:** open, no AC.
- **Occurrences:** 3 on branch `ac/tq-700-run-tests`, 2026-12-21/22. All three were finished by
  hand with `--base-ref f79d1dc4c` (the merge commit just before the TQ-700 work):
  - `TQ-700d-1` (`ff147ebb8`): "at HEAD 'the fix undone' leaves the venv behaviour in place"; the
    interpreter-resolution behaviour existed since `918705be9`. The lane run `wf_232a6b74-a38`
    halted earlier, at the classifier denial of the finish step.
  - `TQ-700e-1` (`4c135ff2e`): "most of TQ-700e-1 landed in 918705be9, so at HEAD 'the fix undone'
    left those tests passing". Lane run `wf_72810b4a-630` also halted earlier at the finish step.
  - `TQ-700a-2` (`5b7b81cfa`): no new code at all (TQ-700a-1, `fb1a99f13`, built `whole_suite`).
    The lane run `wf_52396870-d27` stopped at the red baseline (tests green before the coder).
  The base-ref behaviour itself was seen in the operator's hand runs, not in a lane journal.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`):
  - `templates/workflows-js/fast-lane-ship.js:1730` — `wvFlags = "--ac-root ... --test-root ...
    --base-ref HEAD"`, used by `fastlane-wv-list` (`:1749`) and `fastlane-wv-finish` (`:1761`).
    The lane has no input for another base.
  - `scripts/build_orchestration/wrong_version_gate.py:47` (`--base-ref`, default `HEAD`) and
    `:95-98` (passed on to the consumer sweep and to the writer and runner).
  - `scripts/build_orchestration/_wvr_scope.py:366-394` — `DiffCache.get()`:
    `git diff --name-status -z --no-renames <base_ref> --`, the working tree against the base.
  - `scripts/build_orchestration/_wvr_scope.py:434-466` — `prepare_fix_undone()`: every changed
    non-test, non-AC-store file goes back to `git show <base_ref>:<path>`; created files stay; no
    modified file means `not_applicable` (:464-465).
  - `scripts/build_orchestration/_wvr_verdict.py:133-134` — when no test in scope fails under "the
    fix undone", a blocking `survived` row is added.

## Symptom

The finish step reports a survivor on "the fix undone" ("no test in scope failed under 'the fix
undone'"), although each named wrong version is caught and the tests clearly test the behaviour.
Re-running `wrong_version_gate.py finish` with `--base-ref` set to the commit before the feature
began passes with every wrong version caught.

## Mechanism

"The fix undone" means "the code as it was before this work". The lane equates "this work" with
"this run's uncommitted diff" by passing `HEAD`. On a feature branch built in several lane runs,
earlier runs' commits are part of `HEAD`, so code an earlier AC wrote is treated as already there
before this AC. If this AC's own diff is small (or empty), undoing it removes nothing the tests
depend on.

An older base fixes the TQ-700 cases but is wider than the AC: it also undoes every other AC's code
committed on the branch since that base, so "the fix undone" then tests the whole feature, not
this AC.

## Same root, other gate (recorded, not a separate entry)

The red-baseline gate has the same assumption: it requires the AC's tests to fail before the coder
runs. When the behaviour already exists, they pass, and the lane halts at `release-on-red-baseline-fail`
(`wf_52396870-d27`, `TQ-700a-2`; `wf_254a78e6-ec9`, `TQ-700a-4`, which needed no code because the
step never added the options the AC forbids). For both, the evidence that the tests constrain the
code had to come from a hand-made wrong version instead.

## Detection

A `survived` row on "the fix undone" whose detail is "no test in scope failed", on an AC whose
parent, sibling or prerequisite was committed earlier on the same branch
(`git log <base>..HEAD -- <the AC's declared files>` is not empty).

## Workaround

Run `wrong_version_gate.py finish` by hand with `--base-ref` set to the commit the behaviour began
from (for TQ-700, `f79d1dc4c`), read the verdict, then finish the commit by hand.

## Fix direction (not decided)

1. Let the lane take the base for "the fix undone" as an input, defaulting to the merge base with
   `origin/main` rather than `HEAD`, and record which base was used in the verdict.
2. Better: derive it per AC from the AC record (the commit that last set it `done`, or the commit
   before the first commit that touched its declared files on this branch), so the undo is neither
   too narrow (HEAD) nor too wide (the branch base).
3. For an AC whose behaviour already exists, let the red-baseline gate accept "already green" when
   the wrong-version gate, run against the right base, shows the tests catch the behaviour being
   removed.

**Pattern:** "before this change" approximated by "the last commit", which is right for a one-shot
change and wrong for the N-th change on a branch.
