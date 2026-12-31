---
title: "Fast-lane faults from the TQ-700 build filed as known issues"
date: '2026-12-22'
time: '20:00'
type: manual
components:
  - build_orchestration
  - testing_quality
  - commit_guardian
summary: "Nine new known issues and seven dated occurrences on existing ones record the fast-lane, wrong-version, integrity-plugin and contract-shrinking faults met while building TQ-700, so the next fast-lane version can resolve them."
description: |
  Documentation only. While building the shared test-run step (TQ-700) the fast lane halted or
  misreported several times. Each fault is now a known issue with evidence and a fix direction.

  New entries: seven in build-orchestration, all KI-BO-20261222 (fast-lane tests land in a folder
  at the density cap; a halt releases the whole build set; the commit step asks the commit agent
  to stage everything; the fast lane prints syntax warnings; the fix undone at HEAD misses
  behaviour built earlier on the branch; a wrong version of a loaded pytest plugin alters its own
  run; the claim step parses the whole AC store twice and outruns the command runner's 120 s
  limit, leaving the claimed ids in_progress), testing-quality KI-TQ-20261222 (must_catch names the test-breaker cannot prepare) and
  commit-guardian KI-CG-20261222 (check-contract-shrinking reads `def test_` inside string
  literals as deleted tests and refuses the shrink the file-size ratchet demands).

  Dated occurrences: KI-BO-20260831-1520, KI-BO-20261030 (wrong-version gate stops under auto
  mode and on slow test files), KI-BO-20261104 (wrong-version finish fails in the command
  runner), KI-BO-20261009 (fast-lane changelog publishes absolute local paths), KI-CL-001,
  KI-TQ-20261009 (a shared_layout_reader test that never requests the layout fails a passing
  run) and KI-BO-20261023 (no-op wrong versions are pinned once they survive, so re-preparing
  needs an operator reset).
commits: []
breaking: false
---
