---
title: "KI-ACS-20261223-vitest-cannot-start-on-windows — on Windows every vitest run fails to start, because the launcher runs the extensionless node_modules/.bin/vitest shell script instead of vitest.cmd"
description: "medium — _build_vitest_command (scripts/ac_store/_done_proof_phase_helpers.py) puts node_modules/.bin/vitest first in the argv and _execute_vitest starts it with subprocess.run. On Windows that file is a shell script, so the start fails with WinError 193 and the caller raises JsRunnerUnavailable. The done proof, the red baseline and the wrong-version runs share this launcher, so no JavaScript test can be judged there. Fails closed. Shown with a stand-in script, not yet with a real vitest install."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - ac_store
  - build_orchestration
related_docs:
  - docs/known-issues/ac-store.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261104-wrong-version-finish-fails-in-the-command-runner.md
---

# KI-ACS-20261223-vitest-cannot-start-on-windows — vitest cannot start on Windows

> Filed 2026-12-23. Index: [ac-store.md](../ac-store.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. On Windows a project with vitest tests cannot get a red baseline, a done
  proof or a wrong-version run for them. It fails closed: nothing is reported as passed. CI runs on
  Linux and is not affected.
- **Status:** open, no AC.
- **Occurrences:** 1, shown by a direct check on 2026-12-23. No real vitest project has been run on
  Windows for this entry.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where:**
  - `scripts/ac_store/done_proof.py`, `run_vitest_and_parse`: `vitest_bin` is
    `<project>/node_modules/.bin/vitest`.
  - `scripts/build_orchestration/_fl_vitest_red.py`: builds the same path.
  - `scripts/ac_store/_done_proof_phase_helpers.py`, `_build_vitest_command` and `_execute_vitest`:
    the path goes first in the argv and is started with `subprocess.run`.

## Symptom

`JsRunnerUnavailable: vitest OS error on launch: [WinError 193]`. The red baseline says "vitest could
not be launched ... The tests were not judged."

## Mechanism

A package manager writes several files for one command on Windows: `vitest`, a shell script without
an extension, and `vitest.cmd`. Windows can start the second one, not the first. The launcher always
picks the first.

## Evidence

Two stand-in files in one `node_modules/.bin/` folder, each started with
`subprocess.run([path, "run"])` on Windows 11:

| File | Result |
|---|---|
| `vitest` (shell script) | `OSError: [WinError 193]` |
| `vitest.cmd` | exit 0, output as expected |

## Fix direction (not decided)

Choose the file to start in one place, used by both callers: `vitest.cmd` on Windows, `vitest`
elsewhere. Check how `.cmd` files treat special characters in arguments, because test paths and the
`--testNamePattern` value are passed on the command line. Starting `node` with vitest's own entry
script avoids the `.cmd` file altogether.

## Related

`TQ-500g-1-xxiv` changes the same launcher (a time limit and a process guard as optional arguments).
Its hanging-vitest test works around this defect on Windows with a start-up file; remove that
workaround when this is fixed.
