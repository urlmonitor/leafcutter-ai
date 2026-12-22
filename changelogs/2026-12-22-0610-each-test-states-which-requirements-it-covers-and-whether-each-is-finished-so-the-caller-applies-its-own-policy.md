---
title: "Each test states which requirements it covers and whether each is finished, so the caller applies its own policy"
date: "2026-12-22"
time: "06:10"
type: manual
components: 
  - testing_quality
  - ac_store
summary: "Each test in the test-run step's answer now lists the ACs its covers tag names, each with its work_status read from the AC store at run time; a test's outcome never depends on those statuses."
description: "TQ-700c-3, TQ-700c-3-i (branch ac/tq-700-run-tests). run_tests.py reads the named AC store once per run and turns each test's covers ids into {ac_id, work_status} items. An id the store does not hold is listed with work_status not_in_store, never dropped and never given a made-up status. An untagged test has an empty covers list."
breaking: false
---

## Entry

- Each test in the answer now has `covers` as a list of `{ac_id, work_status}` items, one per
  AC its `# covers:` tag names. The status is read from the AC store passed with `--ac-root`, once
  for the run.
- An AC id the store does not hold is listed with `work_status: not_in_store`, never left out
  and never given a made-up status. A test with no covers tag has an empty list.
- A test's outcome does not depend on those statuses: a failing test is `failed` whether the ACs
  it covers are todo, active or done. What to make of an unfinished AC is the caller's decision.
