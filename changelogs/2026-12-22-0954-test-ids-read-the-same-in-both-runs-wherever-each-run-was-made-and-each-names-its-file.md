---
title: "Test ids read the same in both runs wherever each run was made, and each names its file"
date: "2026-12-22"
time: "09:54"
type: manual
components: 
  - testing_quality
  - finalize
summary: "Every test id in the test-run step's answer is spelt relative to the checkout, so a base run and a current run made in different directories match each test to its counterpart."
description: "TQ-700b-3 (branch ac/tq-700-run-tests). run_tests.py rebases each node id and file from pytest's working directory to the checkout root; _rt_outcomes.normalise_nodeid strips a leading ./ or an absolute prefix equal to the run's rootdir or code_root, and _rt_compare matches base and current tests by that form. The case-id part after :: is kept exactly as pytest named it."
breaking: false
---

## Entry

- Each test's `nodeid` and `file` in the answer are spelt relative to the checkout, whichever
  directory pytest ran in.
- A before-and-after comparison matches tests by that relative form, so a base run made in a
  temporary checkout lines up test by test with the current run made in the workspace. A leading
  `./` or an absolute prefix naming the run's own root is removed before matching.
- The part of an id after `::` (parametrised case ids, including spaces or non-ASCII characters) is
  never changed.
