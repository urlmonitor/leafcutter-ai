---
title: Enforcement mode is one of three values selected by explicit configuration
date: "2026-12-21"
time: "21:32"
type: manual
components: 
  - testing_quality
summary: "Fast-lane delivery of 'Enforcement mode is one of three values selected by explicit configuration'."
description: "Fast-lane build of TQ-100e-1 (branch fastlane/tq-100e). Built acceptance criteria: TQ-100e-1, TQ-100e-1-i, TQ-100e-1-ii, TQ-100e-1-iii. Files modified: scripts/ac_store/enforcement_mode.py, scripts/ac_store/pytest_ac_enforcement.py, templates/scripts/commit_guardian/commit_guardian.json."
breaking: false
---

## Entry

The AC-gated test enforcement now runs in one of three modes, chosen only by
explicit configuration:

- `report-only` shows every result, including failures, but the run never fails.
- `exclude-unbuilt` hides failures of tests for features that are not done yet,
  loudly, and fails on everything else. This is the behaviour the gate had before.
- `blocking` hides nothing.

The mode comes from the `LEAFCUTTER_TEST_ENFORCEMENT_MODE` environment variable,
otherwise from `testing_quality.enforcement_mode` in `commit_guardian.json`. With
neither set, the mode is `report-only`. An unknown value stops the run with a
message that names the three valid modes. This repository sets
`exclude-unbuilt`, so its test runs behave as before.
