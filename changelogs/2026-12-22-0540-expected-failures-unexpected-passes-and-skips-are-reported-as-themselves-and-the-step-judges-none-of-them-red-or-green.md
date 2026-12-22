---
title: "Expected failures, unexpected passes and skips are reported as themselves, and the step judges none of them red or green"
date: "2026-12-22"
time: "05:40"
type: manual
components: 
  - testing_quality
summary: "The test-run step's answer gains a counts field: how many tests had each per-test outcome. It is a tally only; the step still gives no red or green verdict."
description: "TQ-700c-2 (branch ac/tq-700-run-tests). run_tests.py's answer carries counts, one key per per-test outcome (passed, failed, error, xfailed, xpassed, skipped, not-run, known_failing), zero on paths that run no tests. Expected failures, unexpected passes and skips keep their own outcomes and are never folded into passed or failed."
breaking: false
---

## Entry

- The test-run step's answer has a new `counts` field: for each per-test outcome (`passed`,
  `failed`, `error`, `xfailed`, `xpassed`, `skipped`, `not-run`, `known_failing`), how many tests
  ended that way. An answer that ran no tests carries all zeros.
- An expected failure stays `xfailed`, an unexpected pass stays `xpassed` and a skip stays
  `skipped`; none is reported as `passed` or `failed`.
- The counts are a tally only. The step still says nothing about whether the run is red or green;
  the caller decides.
