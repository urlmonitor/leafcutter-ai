---
title: "AC store: TQ-600a-1 marked done, BO-2400c-1-i retired as superseded by BO-2400c-1-iv"
date: "2026-12-14"
time: "16:00"
type: manual
components:
  - testing_quality
  - build_orchestration
summary: "Two acceptance-criteria records are brought in line with the code on main. TQ-600a-1 (the shared reference layout) is marked done; its code merged earlier. BO-2400c-1-i (stable-prefix churn detection) is retired in favour of BO-2400c-1-iv, because the fast lane builds its context bundle once per run and the prefix cannot drift within a run."
description: "AC store records: docs/acceptance-criteria/testing-quality/TQ-600-suite-feedback-latency/TQ-600a-1.yaml, TQ-600a-1-i.yaml and TQ-600a-1-ii.yaml (work_status todo to done, -ii gains a covering test) and docs/acceptance-criteria/build-orchestration/BO-2400-fast-lane-build/BO-2400c-1-i.yaml (status superseded_by, superseded_by BO-2400c-1-iv, amended_by note). Store records only, no code change."
commits:
breaking: false
---

## Entry

The AC store now says what main already does. `TQ-600a-1` and its two children
`TQ-600a-1-i` and `TQ-600a-1-ii` read `work_status: done`, since the shared reference layout
they describe was merged. `TQ-600a-1-ii` (a failed deploy is cached and never retried) had no
covering test, so one was added: `unit_tests/suite_performance/test_tq_600a_1_ii.py`. `BO-2400c-1-i` is retired: it asked for a
checksum comparison to catch stable-prefix churn across a drive, but the fast lane builds the
context bundle once per run, so there is no churn to catch. `BO-2400c-1-iv`, which is done,
proves the same guarantee with executed-lane tests, and is named as the successor.
