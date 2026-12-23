---
title: "KI-TQ-20261222-must-catch-names-the-test-breaker-cannot-prepare — test-designer writes must_catch names that name no single change to the code (a condition the code does not have, a condition that gates several things, or code outside the name's in-scope files); test-breaker correctly answers could_not_prepare, the name stays owed, and the wrong-version gate stops the build"
description: "high — the must_catch rule in templates/agents/test-designer.md:163-175 asks for one 'drop the <X> condition' per gate condition and a condition-naming wrong version per bug fix, and the only quality test it puts to a name is whether a change to the code can be it (:189-198). Nothing asks whether the name has exactly one reading in the code. test-breaker refuses such names by charter, and _wvr_verdict.py:138-174 counts a could_not_prepare name as unfinished, so the gate does not pass. Seen on 3 TQ-700 fast-lane runs: 'drop the code_root condition' (TQ-700d-4, several readings), 'drop the work_status independence condition' (TQ-700c-3, no such condition), 'an xfail downgrade is reported as the test outcome' (TQ-700c-1, the code is in a file outside the name's in-scope files)."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/known-issues/testing-quality.md
  - docs/known-issues/testing-quality/open-low-ki-tq-20261025-test-designer-eval-residual-gaps.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261023-test-breaker-no-op-alterations.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261222-a-halt-releases-the-whole-build-set.md
---

# KI-TQ-20261222-must-catch-names-the-test-breaker-cannot-prepare — must_catch names with no single reading stop the wrong-version gate

> Filed 2026-12-22. Index: [testing-quality.md](../testing-quality.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high. Each halt comes after the tests and the code are done and green; the whole
  build set is released (`KI-BO-20261222-a-halt-releases-the-whole-build-set`). No wrong verdict:
  the gate fails closed. The defect is in the design the plan step writes, so it reaches every
  route that runs the wrong-version gate, not only the fast lane.
- **Status:** open, no AC.
- **Occurrences:** 3 fast-lane runs on branch `ac/tq-700-run-tests`, 2026-12-22 (test-breaker
  replies and finish verdicts in the run journals):

  | Run | AC | must_catch name (record line) | test-breaker's reason |
  |---|---|---|---|
  | `wf_562adcb9-986` | `TQ-700d-4` | "drop the code_root condition" (`TQ-700d-4.yaml:101`) | "code_root gates several different things (the layout-stale bypass and the RT_CODE_ROOT env var in run_tests.py, the plugin's sys.path insert, the named code_root in the answer), so dropping the condition has more than one reading" |
  | `wf_c8357d87-7b3` | `TQ-700c-3` | "drop the work_status independence condition" (`TQ-700c-3.yaml:100`) | "attach_work_status has no condition tying a test's outcome to work_status, so there is nothing to drop" |
  | `wf_4c0ba331-aa2` | `TQ-700c-1` | "an xfail downgrade is reported as the test outcome" (`TQ-700c-1.yaml:132`) | "the per-test outcome fold ... lives in scripts/ac_store/_rt_outcomes.py, which is not in this name's in-scope files" |

  The operator then wrote those wrong versions by hand and finished each AC. A fourth case the
  operator reported (`TQ-700c-4`) is not confirmed: in `wf_bc62dfdd-374` test-breaker prepared both
  of that AC's names, and the run halted on an unreadable reply instead
  (`KI-BO-20261104-wrong-version-finish-fails-in-the-command-runner`).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`; the AC records are on branch `ac/tq-700-run-tests`):
  - `templates/agents/test-designer.md:163-175` — the must_catch shapes: "revert the fix" plus a
    condition-naming wrong version for a bug fix; one "drop the <X> condition" per gate condition
    plus "the gate always allows" for a gate.
  - `templates/agents/test-designer.md:189-208` — the one question put to each name ("can a change
    to the code under test be this name?"). It filters out names that describe a test defect; it
    does not ask whether the name picks out one change.
  - The test-breaker charter (agent description): a name "that describes behaviour the code does
    not have, or is too vague to act on, is reported as could_not_prepare ... it is never dropped".
  - `scripts/build_orchestration/_wvr_verdict.py:138-151` (`_unfinished`) and `:172-174` — an
    unfinished name sets `reason: "unfinished"` and `gate_passed: false`.

## Symptom

The lane halts at `failing_phase: wrong-version`, `wrong_version_step: finish`. The verdict's
`unfinished` list holds `{"wrong_version": "<name>", "result": "could_not_prepare", "detail":
"wrong version could not be prepared: <reason>"}`. The tests may be fine; nothing was run for that
name.

## Mechanism

1. The designer must write condition names for any clause it judges to be a gate or a bug fix,
   in a fixed "drop the <X> condition" form. For a clause that is not really a gate (TQ-700c-3:
   the outcome is independent of work_status), the form produces a name for a condition the code
   does not have.
2. A name for a value that the code reads in several places (TQ-700d-4: `code_root`) has several
   readings. The designer's one check does not ask for a unique reading.
3. The in-scope files for a name can leave out the file where the named behaviour lives
   (TQ-700c-1). The entry declares no `in_scope_files`; how the writer derived the list it sent
   test-breaker was not traced here.
4. test-breaker is right to refuse (guessing a reading would test the wrong thing), and the runner
   is right to count the refusal as unfinished. Nothing between the plan and the build reads the
   names against the finished code, so the first reader is the gate, at the end of the run.

## Relation to other entries

- `KI-TQ-20261025-test-designer-eval-residual-gaps` is about how the designer's eval scores names
  (token matching), not about live names being preparable. No existing entry covers this.
- `KI-BO-20261023-test-breaker-no-op-alterations` is the opposite failure: a name is prepared, but
  the alteration changes no behaviour.

## Detection

`unfinished` entries with `result: could_not_prepare` whose reason says the name has several
readings, names a condition the code lacks, or points at a file outside the in-scope files.

## Workaround

Write the wrong version by hand (the smallest change that does what the name says, in the file the
reason names), run the guarding test against it, and record the result. Or, before a run, reword the
name in the AC record so it names one change (for example "skip the layout-stale bypass when
code_root is given").

## Fix direction (not decided)

1. Test designer: add a second question per name — does the code I opened have exactly one place
   where this change would be made? If not, name the place ("drop the code_root sys.path insert in
   the plugin"). For a clause that is not a gate, write no "drop the <X> condition" name.
2. Write `in_scope_files` for each guarding entry from the files the designer opened, including the
   file the name's behaviour lives in.
3. Route: when test-breaker answers could_not_prepare with a reason, offer the name back for one
   rewording (by the designer or the operator) before the gate fails, instead of halting the run.

**Pattern:** a name written at plan time, against code that does not exist yet, read for the first
time by a strict reader at the end of the build.
