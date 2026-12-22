---
title: Each test in a before-and-after comparison is sorted into exactly one category
date: "2026-12-22"
time: "07:35"
type: manual
components: 
  - testing_quality
  - finalize
summary: "run_tests.py --compare-base REF runs the tests at a base ref and on the current tree and prints one comparison that sorts every current test into exactly one category."
description: "TQ-700b-1, TQ-700b-1-i, TQ-700b-1-ii (branch ac/tq-700-run-tests). The new _rt_baseline exports the base ref with git archive into a temporary directory; _rt_compare sorts each current test into unchanged_passing, newly_failing, already_failing, fixed, absent_at_base or not_compared. A test the base could not collect never counts as already failing; a test missing at the base is marked absent_at_base without discarding the rest; a comparison of a cut-short or run-level-error run is refused."
breaking: false
---

## Entry

- `run_tests.py --compare-base REF` runs the requested tests twice: once on a copy of the base ref
  (exported with `git archive` into a temporary directory) and once on the current tree. It prints
  one comparison answer that embeds both runs unchanged.
- Every test the current run reports is sorted into exactly one category: `unchanged_passing`,
  `newly_failing`, `already_failing`, `fixed`, `absent_at_base` or `not_compared` (expected
  failures and skips).
- When the step cannot tell whether a failure was already there, it calls it `newly_failing`. A
  test whose file could not be collected at the base never counts as `already_failing`.
- A test that did not exist at the base is `absent_at_base`; the rest of the baseline still counts.
- If either run was cut short, or ended with a run-level error, the comparison is refused
  (`run_incomplete` or `run_not_judgeable`) and no test is sorted.
- The comparison outcome is `failed` when any test is `newly_failing`, otherwise `passed`. Which
  categories block a merge is still decided by the caller.
