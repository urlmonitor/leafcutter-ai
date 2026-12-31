---
title: "The red check says so when the run of the new tests did not finish"
date: "2026-12-31"
time: "08:00"
type: manual
components:
  - testing_quality
  - build_orchestration
  - decision_kernel
summary: "A test run that was cut by its time limit or broke off is refused with a reason of its own and the limit in seconds, no longer as tests that are not red."
description: "TQ-500f-3-viii. verify_red_baseline refuses an unfinished pytest run of new tests with test_run_timed_out or test_run_unfinished and carries the run's message in refusal, also beside a red web test. The build run's question after the second failed red check holds that text. The time limit itself is unchanged."
breaking: false
---

## Entry

Before the code is written, the red check runs the new tests once. When that run took longer than its time limit, the check answered `no_red_outcome_among_new_tests` and listed every test as an error, so a slow test file looked like a wrong one. It now answers `test_run_timed_out` and names the limit in seconds, or `test_run_unfinished` when the run broke off. The test writer gets this text, and the question a build run asks a person holds it. A new Python test whose run did not finish now also stops the check when a web test beside it is red. Tests that fail with errors of their own keep the old reason. The time limit is the same as before.
