---
title: "A wrong version that survives sends the tests back to the test writer"
date: "2026-12-30"
time: "02:15"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "When the tests of a build run miss a deliberately wrong version, the test writer improves the tests instead of the coder writing new code."
description: "A build run whose wrong-version check names a survivor gives its tests back to the test writer with the survivors named, within the three returns a run has (DK-900b-1-vii)."
breaking: false
---

## Entry

Until now, when a deliberately wrong version slipped past the tests of a build run, the coder was asked for new code. New code cannot make a weak test stronger, so the same wrong version could survive again.

- The test writer now gets the tests back and is told which wrong version survived and which test was to catch it.
- The code stays as it is. The new tests must again pass the red check on the unchanged code; then the green check, the review and the wrong-version check run again.
- A run gives its tests back at most three times, for all reasons together. If a wrong version still survives after that, the run asks you to retry, redraft or cancel.
- At that question a retry repeats the check on the same files and sends nothing back; a redraft has the coder draft again.
- Runs that were stopped before this change can be continued.
