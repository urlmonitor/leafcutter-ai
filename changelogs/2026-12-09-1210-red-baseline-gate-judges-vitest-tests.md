---
title: "The red-baseline gate judges vitest tests, and the sweep check keeps earlier records and runs on Python 3.11"
date: "2026-12-09"
time: "12:10"
type: manual
components:
  - build_orchestration
  - testing_quality
  - ac_store
summary: "A frontend ticket whose tests are vitest files could never reach its coder: verify_red_baseline (and so heavy_lane_gate) handed every covers-tagged file to pytest, which cannot run a .spec.ts(x), so every tag read inconclusive and the gate answered no_red_outcome_among_new_tests. TypeScript tags now go to vitest at file level, and the gate stops with js_test_runner_unavailable when vitest cannot run. The ticket generator names a .spec.tsx / .spec.ts file for vitest and playwright entries instead of test_<slug>.py. consumer_sweep.py record merges a re-dispatched test writer's entries with the earlier ones instead of replacing them, and the sweep check's base-export cleanup no longer crashes on Python 3.11."
description: "TQ-500f-3-vii (new): scripts/build_orchestration/_fl_vitest_red.py (new), _fl_red_baseline_support.py, _fl_heavy_lane_gate.py and fast_lane.py route TypeScript covers tags to vitest; test unit_tests/build_orchestration/test_tq500f3vii_vitest_red_baseline.py. TKT-500f-6-iv (new): scripts/ac_store/_gtfa_tests_section.py builds .spec.tsx / .spec.ts file names for vitest and playwright test_spec entries; test unit_tests/ac_store/test_tkt_500f_6_iv_vitest_test_file_names.py. TQ-500g-3-iv (new): scripts/build_orchestration/consumer_sweep.py record merges with the entries still honoured at the new base; templates/agents/test-writer.md updated; test unit_tests/build_orchestration/test_tq500g3iv_record_merges.py. TQ-500g-3-v (new): scripts/build_orchestration/_cs_runs.py _rmtree passes onexc where shutil.rmtree has it and onerror otherwise; test unit_tests/build_orchestration/test_tq500g3v_rmtree_on_python311.py."
commits:
breaking: false
---

## Entry

A frontend ticket whose tests are written for vitest could not get past its first build step:
the check that the new tests fail before the code is written only knew how to run Python
tests, so it never saw a failing vitest test and never let the coder start. That check now
runs vitest for TypeScript test files, and says plainly when vitest cannot be run. Tickets
generated for vitest or playwright tests now name a `.spec.tsx` or `.spec.ts` file instead
of a Python one. A test writer sent back to a ticket no longer wipes the records of the tests
it wrote earlier, and the sweep check no longer crashes on Python 3.11.
