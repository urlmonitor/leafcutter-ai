---
title: "The red gate judges the shared test-run step's answer"
date: "2026-12-22"
time: "13:53"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The fast lane's red gate (verify_red_baseline) now asks the shared test-run step for the newly added covering tests by node id and judges that one answer; its verdict cites the answer's run_id, interpreter and strict value."
description: "TQ-700f-1, TQ-700f-1-i, TQ-700f-1-ii (branch ac/tq-700-run-tests). New scripts/build_orchestration/_fl_step.py calls run_tests.py and maps its answer onto the gate's red / inconclusive / green_at_baseline partition; fast_lane.verify_red_baseline uses it in place of its own pytest parsing. A collection error is inconclusive, never red; a strict xfail of a new test counts red; the test writer's own report is never read. The verdict's interpreter is now the answer's {path, version}; build-feature.js and build-ticket.js print its path in the refusal message. Existing red-gate tests were moved onto the new seam; the idempotency, heavy-lane and gate-record equality checks compare verdicts without the per-run run_id. TQ-700f-1-i's two discrimination tests declare in_scope_files so their wrong versions can be prepared where the behaviour lives (scripts/ac_store)."
breaking: false
---

## Entry

- The red gate asks the shared test-run step for the newly added covering tests by node id, so
  every one of them, including a file that fails to import, gets its own entry, and judges that
  answer alone.
- A failing new test is red; a strict expected-to-fail new test is red; a collection or import
  error is inconclusive and never counts as red; a passing new test is green at baseline. With
  no red among the new tests the gate fails with `no_red_outcome_among_new_tests`.
- The verdict names the `run_id` of the answer it judged, and copies that answer's interpreter
  (`{path, version}`) and strict value. Every outcome it lists is the answer's outcome for the
  same test.
- The test writer's own report of red is never read by the gate.
- The build-feature and build-ticket refusal messages print the interpreter's path.
- Tests that compared two gate runs field for field (idempotency, heavy-lane equality, the gate
  record) now allow only `run_id` to differ, and check that each verdict cites its own.
