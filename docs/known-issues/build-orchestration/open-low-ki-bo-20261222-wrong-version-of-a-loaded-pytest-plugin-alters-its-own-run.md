---
title: "KI-BO-20261222-wrong-version-of-a-loaded-pytest-plugin-alters-its-own-run — when the code under test is a pytest plugin the repository's own pytest.ini loads, the wrong-version runner applies the broken plugin in place and runs the guarding test in a session that loads it, so the broken plugin also judges the test that should catch it and the result reads not_run instead of caught"
description: "medium — the runner writes each alteration into the working tree and runs the tests there (wrong_version_runner.py:207-229); pytest.ini addopts loads -p scripts.ac_store.known_failing_tests (and six other repo plugins) into every session. TQ-700c-4's wrong version 'the gate always allows' makes known_failing_tests.py exempt every test, so the guarding test's failure is turned into an expected failure, and read_one (_wvr_verdict.py:97-98) reads any outcome other than PASSED/FAILED as not_run. Observed by the operator on a hand run of the TQ-700c-4 gate; the not_run verdict itself is not in a run record."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
  - testing_quality
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261030-effect-check-cannot-judge-cli-driven-tests.md
---

# KI-BO-20261222-wrong-version-of-a-loaded-pytest-plugin-alters-its-own-run — the wrong-version harness cannot test a plugin its own pytest loads

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Narrow (only work on a pytest plugin that `pytest.ini` loads), but for that
  work the gate cannot pass, because a wrong version that weakens the plugin also weakens the run
  that should catch it. It fails closed (`not_run` is unfinished), so no wrong verdict is reached.
- **Status:** open, no AC.
- **Occurrences:** 1, `TQ-700c-4` (`scripts/ac_store/known_failing_tests.py`), 2026-12-22, on a hand
  run of `wrong_version_gate.py finish` after the lane halted for another reason (`wf_bc62dfdd-374`
  halted at the finish step on an unreadable reply, see
  `KI-BO-20261104-wrong-version-finish-fails-in-the-command-runner`). The `not_run` result was
  reported by the operator; it is not in a run journal. The mechanism below is read from the code.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`):
  - `pytest.ini:18` — `addopts` loads `-p scripts.ac_store.known_failing_tests`, plus
    `pytest_ac_enforcement` and five `scripts.suite_performance` plugins, into every session.
  - `scripts/build_orchestration/wrong_version_runner.py:207-229` — `_apply_run_restore()`:
    `ctx.gate.apply(wv.name, files)` writes the alteration into the working tree, `_run()` runs the
    tests, and the code is put back in `finally`.
  - `scripts/build_orchestration/_wvr_verdict.py:78-104` — `read_one()`: `PASSED` is `survived`,
    `FAILED` with an assertion kind is `caught`, and any other outcome (`:97-98`, "the test ended
    <outcome>, neither passed nor failed") is `not_run`.
  - The prepared wrong version (journal `wf_bc62dfdd-374`, test-breaker reply): in
    `known_failing_tests.py`, `entry = state.exempt.get(item.nodeid)` becomes
    `entry = state.exempt.get(item.nodeid) or {"ticket_ref": "any", "expiry": None}`, so every
    test is treated as on the known-failing list.
  - `scripts/ac_store/known_failing_tests.py:150-158` (on branch `ac/tq-700-run-tests`, PR #1528) —
    the report hook: a failed call report whose node id has an entry gets `outcome = "skipped"` and
    a `wasxfail` reason, which pytest reports as `XFAIL`.

## Symptom

On the code as written the guarding test passes. Under "the gate always allows" it does fail, but
the broken plugin, loaded into that same pytest session, marks the failure as an expected
(known) failure. The runner reads that outcome as `not_run`, the name stays unfinished, and the
gate does not pass, although the test did notice the wrong version.

## Mechanism

The runner judges a wrong version by running the guarding test in the repository's own pytest
session, with the alteration in the working tree. That is sound for ordinary code: the code under
test and the judge are separate. For a plugin the repository's `pytest.ini` loads, they are the
same file, so the wrong version changes the judge. Here the plugin's job is to turn listed
failures into expected failures; its "always allows" version turns every failure, the guarding
test's included, into an expected failure.

Writing the guarding test so that it runs the plugin in a child pytest (a throwaway project with its
own ini) does not by itself help: the outer session that runs the guarding test still loads the
altered plugin from the working tree.

## Detection

A wrong-version verdict whose unfinished rows are `not_run` with "the test ended XFAIL ..." (or
another non-pass, non-fail outcome) under a wrong version of a module that `pytest.ini`'s
`addopts` names with `-p`.

## Workaround

Prove the plugin's wrong versions by hand: apply each one, run the guarding test in an outer
session that does not load the plugin (for example `-p no:scripts.ac_store.known_failing_tests`;
not tried here), confirm it fails by an assertion, put the code back, and record the result in the
commit message. Do not use `run_tests.py --code-root` for this: it puts the altered copy first on
the session's `sys.path`, so the session would load the altered plugin again.

## Fix direction (not decided)

When an alteration touches a module the repository's pytest configuration loads as a plugin, run the
guarding tests with that plugin disabled in the outer session (`-p no:<name>`) and let the test load
the altered copy itself, or run the outer session from an unaltered copy of the tree. Either way
the judge must not load the code under test.

**Pattern:** a harness that judges a change by running code that the change itself can alter.
