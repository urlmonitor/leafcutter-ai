---
title: 'Consumer discovery: the shared test-run step (run_tests.py)'
description: 'ADR-064 consumer-discovery catalog for run_tests.py, the one test-run step every route and gate will call: three attributed role-proxy discoveries plus the deterministic callers read from code, consolidated into a traceable usage catalog mapped to the TQ-700 AC tree.'
type: explanation
status: draft
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - testing_quality
  - build_orchestration
  - finalize
related_docs:
  - docs/architecture/adrs/ADR-064-persona-discovery-before-feature-planning.md
  - docs/analysis/2026-09-25-duplication-clusters-that-produce-known-issues.md
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100.yaml
  - docs/acceptance-criteria/testing-quality/TQ-400-durable-done-proof/TQ-400.yaml
  - docs/acceptance-criteria/testing-quality/TQ-600-suite-feedback-latency/TQ-600.yaml
---

# Consumer discovery: the shared test-run step (`run_tests.py`)

## What this is

The ADR-064 discovery catalog that precedes the TQ-700 acceptance criteria for `run_tests.py`.
It is not an AC store and not proof of implementation (ADR-064 §4). The step itself is planned by
ADR-086 §4.1-4.2 and ADR-084 §3; at the time of writing both ADRs sit on the unpushed branch
`feature/langgraph-base-runtime-adrs`, not on `origin/main`.

**Source version.** Every repository fact below was read at `origin/main` `77945623a`.

**Proxy disclosure (ADR-064 §2).** Sections 2.1-2.3 were produced by agent role proxies that
loaded their real templates. They are labelled proposals, not interviews with people and not
frequency data. A person's answer outranks every proxy line. No proxy wrote a file.

**Method.** One proxy per agent consumer was given the planned step's contract, its own template
and the code it calls today, and asked for up to five recurring use types with trigger, example,
fields needed back, failure shape and what must not be inferred. The deterministic consumers
(section 2.4) are not roles; they were read from code.

## 1. Consumers in scope and why (ADR-064 §1)

| Consumer | Kind | Real source | Why in scope |
|---|---|---|---|
| test-writer | agent role (proxy) | `templates/agents/test-writer.md` | Its Step 4 red check is a test run; it states its own red rule today (:1120-1143). |
| test-runner, and python-coder through it | agent role (proxy) | `templates/agents/test-runner.md`, `templates/agents/python-coder.md` | Every inner-loop, red, green, regression and mutation run in quick-fix goes through it. |
| finalize-feature test steps + test-failure-triage | route + agent role (proxy) | `templates/workflows-js/finalize-feature.js`, `templates/agents/test-failure-triage.md` | Baseline, post-merge, deploy-parity and recovered-baseline runs; triage compares them. |
| fast-lane gates | deterministic | `scripts/build_orchestration/fast_lane.py` `verify_red_baseline` (:268), `_fl_coverage.py` `verify_green_and_coverage` (:23) | The tier-3 graph's red and green gates; `verify_red_baseline` becomes the one definition of red. |
| done-proof oracle | deterministic | `scripts/ac_store/done_proof.py` `_run_pytest_and_parse` (:1262) | Already the most hardened runner (strict, project interpreter, cwd anchor, budget, incomplete sentinel). |
| wrong-version runner | deterministic | `scripts/build_orchestration/_wvr_pytest.py` (:164) | Runs strict pytest under each prepared wrong version (TQ-500g). |
| `ac_proof` (planned) | deterministic, later step | ADR-086 §4.1 | Builds on this step's per-test answer; its needed fields are in section 4. |
| AC-driven build graph, quick-fix graph, finalize graph (planned) | graph nodes | ADR-086 §2-3 | Each calls `run_tests.py` as a Python node and branches on its typed answer (ADR-084 §1.4, §3.1). |

No required role template was missing.

## 2. Usage catalog

### 2.1 test-writer (proxy)

- **TW-1 Red check of new tests.** Needs `outcome`, command and interpreter used, collected
  count, and per test `nodeid`, `ac_id`, `outcome`, new-or-pre-existing, verbatim failure
  message (feeds `red_baseline.error`, test-writer.md:1258-1273). A collection error is never
  `failed`; zero collected is an error; a test with no result is named.
- **TW-2 Kind of red for declared tests.** Needs a per-test `kind` (absence | assertion) read from
  the run, never from the writer's label (fast_lane.py:289-300), and named refusals.
- **TW-3 Existing-test sweep by paths.** Needs scope by paths, no red judgement, per-test outcome.
  Must not be read as "the suite is clean".
- **TW-4 Observed answers.** One nodeid, its outcome, its message and a citable run id.
- **TW-5 (weak, from KI-TQ-20260901-1655 only).** File of the failing frame per test, so a red
  raised inside the test file can be told apart from one raised by the code under test.

### 2.2 test-runner and python-coder (proxy)

- **TR-1 Red verification** (quick-fix.js:438-471). `error` is never red; `passed:false` alone is
  not red.
- **TR-2 Green verification of named tests** (python-coder.md:307, :334-339). Status per nodeid to
  match each red-baseline entry; exit 0 or xfailed is not green.
- **TR-3 Regression check against a before run** (quick-fix.js:705-724). Before and after status
  per test, split into newly failing and already failing.
- **TR-4 Suite chosen from changed files** (test-runner.md:89-123). The resolved scope, counts,
  per-failure file, type, traceback tail and a rerun command; "no relevant change" kept apart from
  "no test ran".
- **TR-5 Mutation proof** (quick-fix.js:731-770). The same answer twice; today it runs bare
  `python -m pytest` and counts a collection error as red.

### 2.3 finalize-feature + test-failure-triage (proxy)

- **FT-1 Pre-merge baseline, full suite** (finalize-feature.js:549-574, :673). Needs failing and
  erroring ids, commit sha, interpreter, deploy result, selection, strict flag, collected count,
  exit code, duration.
- **FT-2 Post-merge full run** (:903-922). Same fields as FT-1 so the two runs can be compared.
- **FT-3 Deploy-parity re-run of named ids** (:946-996). A result for every requested id,
  including not-collected; a missing id has not "cleared".
- **FT-4 Recovered baseline on main** (:1034-1085). Per id, including "not present on main"; the
  narrower selection is recorded.
- **FT-5 Triage input** (test-failure-triage.md:110-126). Identically normalised ids in both runs,
  a file per id, and a run-level comparability flag.

### 2.4 Deterministic callers (read from code)

- **DC-1 `verify_red_baseline`** needs per-test outcome and failure kind for the newly added
  covering tests, from one strict run under the project interpreter.
- **DC-2 `verify_green_and_coverage`** needs per-test pass/fail for every covering test of each
  AC id, and must tell "no covering test" from "covering test failed".
- **DC-3 done-proof / `ac_proof`** needs every parametrised case of a linked test, not the first
  match (KI-ACS-20260925-done-proof-parametrised-first-match), and an incomplete run that never
  reads as failing ids (KI-TQ-20260914-1050).
- **DC-4 wrong-version runner** needs the same answer for a single nodeid run against an altered
  copy, from the copy the test actually imports (the KI-TQ-20260831 mutation-probe known issue in
  `docs/known-issues/testing-quality/`).

## 3. Defects the discovery found in today's runs

Recorded so the ACs can name them. Severity is the proxy's reading, not a filed grade.

1. `pytestFailedIds` matches only `FAILED`, and `pytest.ini` sets `--continue-on-collection-errors`,
   so an erroring test exits 1 with no id. In the deploy-parity re-run such a test counts as
   cleared and can flip the run to passed (finalize-feature.js:577-579, :963, :987-993).
2. A malformed post-merge reply falls back to `failing_tests: []`; triage then receives an empty
   list and answers `blocks_finalization: false` (finalize-feature.js:917-920, :1099;
   test-failure-triage.md:255-260).
3. Finalize never sets `AC_ENFORCE_STRICT` and calls `python3`, not the workspace interpreter
   (finalize-feature.js:560, :565, :959); its post-merge run is an LLM report, its baseline a
   fixed command, so the two are not comparable.
4. Exit codes 2-5 are flattened into one `run_failed`; a recovered baseline naming one id absent
   from main exits 4 and discards the whole baseline (finalize-feature.js:572, :1064-1077).
5. quick-fix reports an empty related-tests set as `passed` (quick-fix.js:705) and checks strict
   mode by substring (quick-fix.js:453, :665).
6. Four definitions of red disagree: test-writer "non-zero exit, all new tests" with ImportError
   counting (test-writer.md:1132, :1141, :1326); `verify_red_baseline` "at least one newly added
   test FAILED or XFAIL, collection ERROR inconclusive" (fast_lane.py:282, :442); quick-fix
   "ImportError is an error, not red" (quick-fix.js:419-424); KI-TQ-011 recommends
   `xfail(strict=True)` while test-writer forbids xfail marks (test-writer.md:958).

## 4. Fields `ac_proof` will need from the answer

Per test: `nodeid`, `file`, `function` (AST-resolved, async and decorated included), parametrised
`case_id`, `outcome`, `kind` (assertion | absence | not-run), `covers` (every AC id on its tag),
`message`. Per run: `run_id`, `scope` as resolved, `collected`, `strict`, `interpreter` and its
source, `layout` state (fresh | rebuilt | refused), `commit`, `exit_code`, `outcome`, `reason`.
`ac_proof` must be able to decide "every case of every linked test passed" from these fields alone,
without re-running pytest or parsing text.

## 5. Mapping to the AC tree

Every need above maps to a TQ-700 L1/L2 or to an explicit out-of-scope line in the L0; the mapping
is recorded in the AC records' `doc_links` and `scope` once authored. Out of scope by decision:
TW-5 (traceback-frame origin) is left to KI-TQ-20260901-1655's own fix; KI-TQ-010 (can a passing
test fail) stays with TQ-500, which uses this step to run the tests.

## 6. Open questions

1. Does a person agree that an empty scope is refused as `error` (reason `empty_selection`)
   rather than passed, overriding quick-fix.js:705?
2. Is `xfail(strict=True)` an accepted red-baseline form (KI-TQ-011), or does strict mode report
   it as its own outcome that `verify_red_baseline` decides on?
</content>
</invoke>
