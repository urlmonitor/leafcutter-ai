---
title: A covers tag naming a missing AC is enforced and flagged before pytest
date: "2026-12-21"
time: "16:00"
type: manual
components:
  - testing_quality
  - ac_store
summary: "Tests whose covers tag names an AC absent from the store are enforced and named; a new linkage-integrity check finds those tags from the test tree before any pytest run."
description: "Fast-lane build of TQ-100b-1 (branch fastlane/tq-100b-1-rerun). Built acceptance criteria: TQ-100b-1, TQ-100b-1-i, TQ-100b-1-ii, TQ-100b-1-iii, TQ-100b-2. Files modified: scripts/ac_store/pytest_ac_enforcement.py, scripts/ac_store/test_enforcement.py; new scripts/ac_store/linkage_integrity_check.py."
breaking: false
---

## Entry

- The AC enforcement plugin records every failing test whose covers tag names an AC that is not in
  the AC store. Such a test stays enforced (it is never masked as informational), and the end of
  the run names each one as a dangling reference.
- New `scripts/ac_store/linkage_integrity_check.py`: run with `--test-root <tests> --ac-store-root
  <store>` before pytest, it reads the covers tags with the done-proof tag reader and exits 1
  naming every tag whose AC is absent. `--records <file>` takes a JSON list of
  `{test_id, covers_tag}` instead. It prints how many tags it read and refuses (exit 2) a test
  root that does not exist. Hooking it into CI is TQ-100c-2's part: on today's tree it flags 21
  ids (KI ids, old ticket numbers such as `AC-2`, and ACs no longer in the store).
- An AC without a `work_status` field now counts as present in the store (it is still enforced).
  Before, it was left out of the AC cache, so a tag naming it would have read as dangling.
- Tests now pin the behaviour the plugin already had: a test linked to a not-done AC is
  informational, it turns enforced when the AC flips to done with no test edit, a test linked to
  a done AC is enforced, and the store is read once per session with the same enforced set under
  any test order.
- TQ-100b-1-iii is now assigned to python-coder (it was test-runner, which cannot write code).
