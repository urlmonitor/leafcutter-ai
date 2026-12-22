---
title: "Tagged Test Enforcement — Informational, Enforced and Unlinked-Enforced States"
description: "L3 state view of a test tagged with a covers comment, as the pytest enforcement plugin classifies it at session start: informational while its covering AC is not done (an assertion failure is masked as XFAIL), enforced once the AC is done (a failure blocks the run), and unlinked-enforced when the tag names no AC in the store (a failure blocks and the tag is flagged as dangling). Each transition names the change that causes it, and the prose shows how the three enforcement modes change which states block."
type: architecture
flight_level: L3-Component
diagram_type: state
status: draft
parent: docs/architecture/components/phantom-done-prevention.md
created: 2026-12-22
last_updated: 2026-12-22
source_ticket: null
components:
  - testing_quality
  - ac_store
related_docs:
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-1.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-2.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100c-2.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100e-1.yaml
  - docs/explanation/traceability-guardrails.md
related_code:
  - scripts/ac_store/pytest_ac_enforcement.py
  - scripts/ac_store/enforcement_mode.py
  - scripts/ac_store/test_enforcement.py
  - scripts/ac_store/linkage_integrity_check.py
  - scripts/ac_store/known_failing_tests.py
tags:
  - testing-quality
  - test-gate
  - ac-enforcement
  - TQ-100b-3
---

# Tagged Test Enforcement — Informational, Enforced and Unlinked-Enforced States

This page shows when a test tagged `# covers: <AC-ID>` starts blocking the test run
(TQ-100b-3). The pytest plugin `scripts/ac_store/pytest_ac_enforcement.py` decides it. The
plugin reads the AC store once per pytest session and puts every tagged test into one of three
states, based on the covering AC's `work_status`. A test without a covers tag is not touched by
the plugin. It passes or fails as plain pytest decides.

**The diagram shows the `exclude-unbuilt` mode.** This repository sets that mode in
`scripts/commit_guardian/commit_guardian.json`. The other two modes change which states block.
See [How the enforcement mode changes the states](#how-the-enforcement-mode-changes-the-states).

```mermaid
stateDiagram-v2
    state "Informational - an assertion failure is masked as XFAIL and does not block" as Informational
    state "Enforced - a failure blocks the run" as Enforced
    state "Unlinked-enforced - a failure blocks the run and the tag is flagged as dangling" as Unlinked

    [*] --> Informational : session start - covering AC is in the store, work_status is not done
    [*] --> Enforced : session start - covering AC is in the store, work_status is done or empty
    [*] --> Unlinked : session start - covers tag names no AC in the store
    Informational --> Enforced : AC work_status set to done - takes effect at the next session start, no test edit
    Enforced --> Informational : AC work_status moved off done - takes effect at the next session start
    Informational --> Unlinked : AC removed from the store, or the tag edited to an unknown id
    Enforced --> Unlinked : AC removed from the store, or the tag edited to an unknown id
    Unlinked --> Informational : AC added with work_status not done, or the tag fixed
    Unlinked --> Enforced : AC added with work_status done, or the tag fixed

    note right of Informational
        Only an AssertionError in the call phase is masked.
        Any other exception, and any setup or teardown error, still blocks.
    end note
    note left of Enforced
        An xfail marker, a pytest.xfail() call or an unconditional skip marker
        is turned back into a failure. Only the known-failing allowlist (TQ-100d) exempts it.
    end note
```

Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)

## When a test starts blocking the run

In `exclude-unbuilt` mode, a failing tagged test blocks the run in these cases:

- It is **Enforced**: its covering AC's `work_status` is `done` in the AC store when the session
  starts.
- It is **Unlinked-enforced**: its covers tag names no AC in the store.
- It is **Informational**, but it failed with an exception other than `AssertionError`, or in
  setup or teardown. Those errors are never masked.

The move from Informational to Enforced needs no edit to the test. Setting the AC's
`work_status` to `done` is the only trigger. The store is read once per session, so the change
takes effect at the next pytest run, never part-way through a run.

## The states

| State | Condition at session start | What a failure does |
|---|---|---|
| Informational | The covering AC is in the store and its `work_status` is set to anything other than `done` | An assertion failure in the call phase is rewritten to pytest's own expected-failure form (`outcome = "skipped"` plus `wasxfail`). The terminal shows XFAIL, and the exit status stays unchanged. The plugin prints an `AC-ENFORCEMENT [MASKED FAILURE]` line for the test and a `MASKED FAILURES` summary at the end of the session |
| Enforced | The covering AC is in the store and its `work_status` is `done`, or it has no `work_status` at all (fail-safe) | The failure counts as a real failure and the run fails. A self-downgrade by the test is refused (see the note in the diagram) |
| Unlinked-enforced | The covers tag names an AC id that is not in the store. An unreadable store gives the same result: the plugin then sees an empty store, so every tagged test lands here | The failure counts as a real failure. The test and its tag are recorded as a dangling reference and named in red at the end of the session |

## The transitions

| Transition | What causes it | Where in the code |
|---|---|---|
| Start → any state | The first tagged failure in a session reads the AC store into a cache (`_get_ac_cache`). `classify_by_work_status` then returns `informational` or `enforced`. An id that is missing from the cache is also recorded as dangling | `pytest_ac_enforcement._get_ac_cache`, `pytest_runtest_makereport`; `test_enforcement.build_ac_work_status_cache`, `classify_by_work_status` |
| Informational → Enforced | The AC's `work_status` becomes `done`, for example when its feature merges. The test file is not changed | `classify_by_work_status` (`work_status == "done"` returns `enforced`) |
| Enforced → Informational | The AC's `work_status` is moved off `done`. The plugin accepts this. `linkage_integrity_check --test-root` reports it as a violation when a covering test fails (TQ-100c-2-ii) | `classify_by_work_status`; `linkage_integrity_check` |
| Informational or Enforced → Unlinked-enforced | The AC id disappears from the store (deleted or renamed), or the covers tag is edited to an id the store does not have | `pytest_runtest_makereport` (`ac_id not in cache` records the dangling tag; `classify_by_work_status` returns `enforced`) |
| Unlinked-enforced → Informational or Enforced | The missing AC is added to the store, or the tag is corrected. Its `work_status` then picks the state | `classify_by_work_status` |

## How the enforcement mode changes the states

`scripts/ac_store/enforcement_mode.py` resolves the mode once per session. It reads the
environment variable `LEAFCUTTER_TEST_ENFORCEMENT_MODE` first, then
`testing_quality.enforcement_mode` in `commit_guardian.json`. If neither is set, the mode is
`report-only`. An unrecognised value stops the session with a usage error before any test runs.

| Mode | Informational | Enforced and Unlinked-enforced |
|---|---|---|
| `report-only` (used when nothing is set) | Not masked. The failure shows as FAILED | Shows as FAILED. In this mode **no state blocks**: `pytest_sessionfinish` turns a tests-failed exit status into success |
| `exclude-unbuilt` (this repository) | Masked as XFAIL, as drawn | Blocks, as drawn |
| `blocking` | Not masked. The failure blocks, and the plugin prints an `AC-ENFORCEMENT [STRICT]` line | Blocks |

`AC_ENFORCE_STRICT=1` (or `true`, `yes`, `on`) turns `exclude-unbuilt` into the same behaviour
as `blocking` for that run. Under `report-only` it changes nothing, because the exit status is
still turned into success. Refusing a done-AC test's own xfail or skip happens in every mode.

## Legend

| Element | Meaning |
|---|---|
| Rounded box | A state of one tagged test for one pytest session. The text after the dash says what a failure does in that state |
| Arrow from `[*]` | The plugin classifies the test at the start of a session |
| Arrow between states | A change to the AC store or the tag that moves the test to another state. It takes effect at the next session |
| Note | An exception to the state's rule, or a refusal inside that state |

## Cross-Links

- Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)
- Requirements: [TQ-100b](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b.yaml),
  [TQ-100b-1](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-1.yaml),
  [TQ-100b-2](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-2.yaml),
  [TQ-100c-2](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100c-2.yaml),
  [TQ-100e-1](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100e-1.yaml)
- Background: [Traceability guardrails](../../explanation/traceability-guardrails.md)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-22 [architecture-diagram-author, TQ-100b-3]:
  Initial creation. The scaffold scripts/scaffold/new_arch_doc.py that
  write-c4-diagram step 4 requires is missing from this repository, so the
  frontmatter and the Legend were written by hand. This follows the
  standing scaffold-free pass recorded in c3-025 (decision
  dec-b10271ebb40b9eaa). The frontmatter takes the shape of the sibling L3
  state diagram c3-025. The states and transitions are drawn from
  pytest_ac_enforcement.py, test_enforcement.py and enforcement_mode.py as
  they stand on main after TQ-100e-1 (#1536).
====================================================================
-->
