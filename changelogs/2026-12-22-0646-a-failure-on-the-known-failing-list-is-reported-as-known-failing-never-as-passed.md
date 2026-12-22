---
title: "A failure on the known-failing list is reported as known-failing, never as passed"
date: "2026-12-22"
time: "06:46"
type: manual
components: 
  - testing_quality
summary: "A test on the project's known-failing list that fails is reported by the test-run step as known_failing, with its verbatim failure message, the list entry's expiry and its ticket reference."
description: "TQ-700c-4 (branch ac/tq-700-run-tests). known_failing_tests.py attaches the matched list entry's ticket_ref and expiry to the test's report; the run_tests.py plugin carries them into the answer beside the failure message. A listed failure counts as known_failing and does not fail the run; an unlisted failure in the same run still does."
breaking: false
---

## Entry

- A failing test that is on the project's known-failing list is reported as `known_failing`, never
  as `passed`. Its entry carries the verbatim failure message, the list entry's `expiry` and its
  `ticket_ref`.
- `known_failing_tests.py` now attaches the matched entry's ticket reference and expiry to the
  test's report, so the facts also cross an xdist worker boundary.
- A listed failure does not fail the run on its own: with one listed failure and one passing test
  the run outcome is `passed`. A failing test that is not on the list in the same run still makes
  the outcome `failed`.
