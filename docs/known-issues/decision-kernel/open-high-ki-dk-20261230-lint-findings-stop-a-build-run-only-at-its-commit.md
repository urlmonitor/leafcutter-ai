---
title: "KI-DK-20261230-lint-findings-stop-a-build-run-only-at-its-commit — a lint finding in a drafted file is found only by the commit of a build run, and the run cannot be continued after a repair"
description: "high — no step of a build run before the commit looks at lint. The lint check of the commit then refuses the run after every paid step, no author gets the finding, and a repair by hand makes the run refuse its own file."
type: reference
category: reference
status: active
created: '2026-12-30'
last_updated: '2026-12-30'
components:
  - decision_kernel
  - build_orchestration
related_docs:
  - docs/known-issues/decision-kernel.md
  - docs/known-issues/README.md
  - docs/how-to/answer-or-cancel-a-waiting-run.md
---

# KI-DK-20261230-lint-findings-stop-a-build-run-only-at-its-commit — a lint finding in a drafted file ends a build run at its commit

> Filed 2026-12-30. Index: [decision-kernel.md](../decision-kernel.md).
> Filename severity is the index bucket (`high`); the grading is on the line below.

- **Severity:** high. All model steps are paid for, nothing is delivered, and the run cannot be
  continued. Nothing wrong is committed.
- **Status:** open. `DK-900b-1-ix` brings the finding to the author of the file before the commit.
  `DK-900b-3-i` handles every commit a check refuses.
- **Occurrences:** 1 (run `gr-build-37880354`, `DK-900b-1-viii`)
- **First seen:** 2026-12-30 · **Last seen:** 2026-12-30
- **Where** (`origin/main` `75df6a2cd`):
  - `kernel/graphs/build_run/gate_steps.py`: the red and the green gate run the tests, not lint.
  - `kernel/graphs/workspace_steps/tree.py`, `Ledger.verify()`: a file of the run that somebody changed
    stops the run (`run_files_changed`).

## Symptom

The run fails at the step `commit` with the code `check_failed`:

> not committed (hook_failed, hook Check Lint Gate (BP-1300e-1 — CI lint parity)): [...]
> test_dk_900b_1_viii_progress.py:84:45: F811 Redefinition of unused `drafted` [...]
> lint gate: 4 finding(s) in 1 file(s)

## Mechanism

1. The test writer drafted a file with four F811 findings. The tests were red and then green as they
   should be, and the review passed.
2. The first step that looks at lint is the commit, 65 minutes after the start.
3. The run is marked as restartable, but no step gives the finding to an author, so a restart meets
   the same finding.
4. After a repair by hand the file differs from the one the run wrote, and the run refuses it as
   changed by someone else.

Proven by putting the kept drafts to the same check again: it gave the same four findings. Of the 17
build runs with kept drafts, four had findings in one of their drafts (F811, F401, TRY300, TRY003).

## Detection

A run that failed at `commit` with `check_failed` and a remedy that names "Check Lint Gate".

## Workaround

Repair the file by hand in the workspace of the run, run the gates and the commit by hand, and end the
run. Do not try to continue it.

## Fix direction

- `DK-900b-1-ix`: the red and the green gate also put the drafted files to the lint check of the commit.
- `DK-900b-3-i`: what happens after a refused commit, whatever check refused it.
