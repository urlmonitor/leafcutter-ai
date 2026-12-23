---
title: "The green gate is the one definition of now working, it judges the shared step's answer, and it tells no test from a failing test"
date: "2026-12-22"
time: "23:41"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The fast lane's green gate now asks the shared test-run step for the batch's covering tests and counts only a passed test as working: xfailed, xpassed, skipped and not-run all keep the gate red."
description: "TQ-700f-2 and TQ-700f-2-i (branch ac/tq-700-run-tests). verify_green_and_coverage in scripts/build_orchestration/_fl_coverage.py judges the answer of run_tests.py, cites its run_id, and takes red-baseline node ids through the new --red-baseline-nodeids option of fast_lane.py, so a renamed red test is named not-run instead of being replaced by a passing newcomer."
breaking: false
---

## Entry

The fast lane's green gate (`verify_green_and_coverage`) now has one definition
of "now working": the test passed in the shared test-run step's answer.

- The gate asks `run_tests.py` for the batch's covering tests by AC id and
  judges that one answer. The verdict carries the answer's `run_id`.
- Only `passed` counts. An xfailed, xpassed or skipped test, or one that did not
  run, is listed in `failing` with its outcome and keeps `green` false.
- An AC of the batch with no covering test in the answer is listed in
  `uncovered_ac_ids`.
- `fast_lane.py verify_green_and_coverage` takes `--red-baseline-nodeids`. Each
  red-baseline test is requested by its exact node id. One that no longer
  exists is named `not-run` / `not_collected`, and a passing test under a new
  name does not stand in for it.

Files: `scripts/build_orchestration/_fl_coverage.py`, `_fl_step.py`,
`_fl_cli.py`, `fast_lane.py`.
