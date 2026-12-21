---
title: "Testing quality: TQ-700, one shared test-run step that gives one verdict everywhere"
date: "2026-12-21"
time: "22:00"
type: manual
components:
  - testing_quality
summary: "Adds the approved TQ-700 requirement tree for run_tests.py, the one shared test-run step every route and gate will call, starting as a LangGraph node (ADR-084, ADR-086 §4). After it is built, red and green have one definition everywhere, and a run that checked nothing can never look like a pass. Store records and a consumer catalog only, no code change."
description: "docs/acceptance-criteria/testing-quality/TQ-700-one-test-verdict/: the L0 TQ-700, L1s TQ-700a..g and 60 L2/L3 records, all readiness approved at priority high. TQ-700f-4-i is split into TQ-700f-4-ia and TQ-700f-4-ib and kept as superseded. docs/analysis/2026-12-21-run-tests-consumers.md is the ADR-064 consumer catalog the tree was derived from."
commits:
breaking: false
---

## Entry

The store now has the requirements for one shared test-run step, `run_tests.py`. Today quick-fix,
finalize, the fast-lane gates, done-proof and the test-runner and test-writer agents each run tests
their own way, and they disagree on what "red", "green" and "passed" mean.

The tree asks the step to:

- run exactly the tests asked for, by AC id, by paths or the full suite, and name what it covered;
- compare a run against a base so a new breakage is told apart from one that was already there;
- always run strict, with the workspace's own interpreter, and refuse or rebuild a stale deployed
  layout;
- answer with one outcome, `passed`, `failed`, `error` or `incomplete`, where a run that collected
  nothing is never `passed`;
- leave `verify_red_baseline` as the one definition of red;
- return every per-test result in one JSON answer that later checks, including `ac_proof`, read.

Each replaced known issue gets a regression test that runs against the step. Overlaps with TQ-100,
TQ-400, TQ-500 and TQ-600 are resolved in the L0 notes. The ADR-086 §7.1 freeze holds: no JS
route adopts the step through shell-runner.

Every record is `approved` at priority `high`.
