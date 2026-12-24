---
title: "The untagged-done limit follows the count down to 150"
date: "2026-12-24"
time: "05:15"
type: manual
components:
  - ac_store
summary: "Lowers the limit for finished criteria without a linked test from 155 to 150, so the test suite passes on main again."
description: "PR #1600 added the missing test_rationale to five finished documentation criteria, so they no longer count as untagged. The limit in unit_tests/docs/test_artifact_graph_covers_scope.py stayed at 155, and the KM-ADM-005-1 test failed on main and on every pull request."
breaking: false
---

## Entry

PR #1600 gave five finished documentation criteria the reason they lacked for needing no test. They no longer count as untagged, and the count fell from 155 to 150. The limit now follows it, so one more finished criterion without a test or a reason fails the check again.
