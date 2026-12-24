---
title: "KI-BO-20261223-a-wrong-version-that-never-ends-runs-out-the-whole-budget — a prepared wrong version that removes a loop's stop condition hangs its tests when they put no cap on the loop, so the wrong-version run waits out the full pytest budget (330 s) and every test reads not_run instead of caught"
description: "medium — DK-700f-5-iii names the wrong version 'drop the spent budget condition' (DK-700f-5-iii.yaml:77). With that condition gone, the BA lint loop (kernel/standalone_agent/ba_lint/ba_lint_loop.py:261, while len(rounds) < MAX_SPECIALIST_CALLS) has no other end when every round comes back fixable, and the tests as first written put no cap on specialist calls. In DK-700f-5 wrong-version run 1 on 2026-12-23 the run timed out at 330 s. A cut-short run gives not_run for every test (_wvr_verdict.py:123-125), never caught, so the gate cannot pass. The tests were then given a call cap (_lint_support.py:55, :125-151) that makes an unbounded loop fail at once. Nothing in the test writer's instructions or the gate asks for such a cap."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - build_orchestration
  - testing_quality
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261023-gate-verdicts-sensitive-to-machine-load.md
---

# KI-BO-20261223-a-wrong-version-that-never-ends-runs-out-the-whole-budget — a hanging wrong version reads as not run

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The gate fails closed: a hang is never read as a pass. But it costs the
  whole pytest budget per such wrong version, the result says "cut short" rather than pointing at
  the missing cap, and the work cannot finish until someone changes the tests.
- **Status:** open, no AC.
- **Occurrences:** 1. `DK-700f-5`, wrong-version run 1, 2026-12-23, Windows: the run for the
  "spent budget" wrong version timed out at 330 s.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`):
  - `docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-5-iii.yaml:77`:
    `must_catch: "drop the spent budget condition"` on
    `test_spent_budget_rejects_and_unsound_check_stops_without_publish`.
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:261-262`: the loop runs while
    `len(rounds) < MAX_SPECIALIST_CALLS` and the last round is fixable. Without the first
    condition, a provider that always returns a fixable draft keeps it going.
  - `scripts/build_orchestration/_wvr_pytest.py:238` takes the budget from
    `done_proof._resolve_pytest_timeout_seconds` (30 s floor plus 300 s per file,
    `scripts/ac_store/done_proof.py:278-279`); `:248-251` turn a timeout into
    `PytestRun("timeout", ...)`.
  - `scripts/build_orchestration/_wvr_verdict.py:123-125`: a run that is not `ran` gives
    `not_run` for every test of that wrong version.
  - The merged tests now cap the calls: `unit_tests/standalone_agent/dk_700f_5/_lint_support.py:55`
    (`CALL_BUDGET = 2`) and `:125-151` (`script_specialist` raises on a call past the budget, "so an
    unbounded loop fails instead of hanging"). The final gate of `DK-700f-5` passed (19 caught,
    0 survived, per the PR #1583 merge message).

## Symptom

A wrong-version run ends with every test of one wrong version `not_run`, detail
"the run was cut short (timeout): pytest exceeded its 330.0s timeout budget". The wrong version
removes a bound on a loop, retry or recursion.

## Mechanism

1. The test-breaker prepares exactly the named wrong version; removing a stop condition is a
   legitimate wrong version.
2. If the tests drive the loop with a fake that never says stop and has no cap of its own, the
   altered code runs until pytest is killed.
3. The runner cannot tell "hung because the test would have caught it" from "hung for an
   unrelated reason", so it reports `not_run`. That is the safe reading, but it gives no pass for a
   test design that only lacks a cap.

## Detection

A `not_run` verdict with a timeout detail on a wrong version whose name describes dropping a
limit, stop or budget.

## Workaround used

Give the test's fake a call cap that fails the test at once when exceeded, then rerun the gate.

## Fix direction (not decided)

- Test writer: when a must-catch name removes a bound, require a fake with a hard call cap (or a
  per-test timeout) so the wrong version fails fast.
- Runner: run a wrong version under a shorter budget derived from the code-as-written run time,
  and name a timeout under a wrong version as such in the gate's answer, with the advice above.
