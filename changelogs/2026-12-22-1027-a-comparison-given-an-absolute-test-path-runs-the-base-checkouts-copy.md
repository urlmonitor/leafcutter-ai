---
title: "A comparison given an absolute test path runs the base checkout's own copy"
date: "2026-12-22"
time: "10:27"
type: manual
components: 
  - testing_quality
  - finalize
summary: "run_tests.py --compare-base with an absolute --paths entry no longer reports a regression as passed: the base run now runs the base checkout's copy of the test, and an absolute path outside the test root is refused."
description: "TQ-700b-1-iii (quick-fix, branch ac/tq-700-run-tests). run_request re-spells each absolute --paths entry under --test-root as a test-root-relative path before either run of a comparison, keeping any ::node part. Before, the base run inside the temporary git-archive checkout was handed the absolute path unchanged, ran the current tree's file, and the regression came out as outcome passed and absent_at_base. An absolute entry outside the test root is refused with request_invalid."
breaking: false
---

## Entry

- In a before-and-after comparison (`--compare-base` or `--base-answer`), an absolute `--paths`
  entry inside `--test-root` is read relative to the test root, so the base run checks the base
  checkout's copy of the test. A test that broke is now sorted `newly_failing` and the comparison
  outcome is `failed`, the same as when the path is given relative.
- An absolute `--paths` entry outside `--test-root` is refused before any run, with outcome
  `error` and reason `request_invalid`, because it has no counterpart in the base checkout.
- Single runs, and relative paths, are unchanged.
