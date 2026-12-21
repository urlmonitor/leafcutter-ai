---
title: "Approval step holds a leaf code AC that has no test contract"
date: "2026-12-15"
time: "15:00"
type: manual
components:
  - ac_store
  - ac_driven_dev
summary: "approve_acs.py no longer approves a leaf code requirement that has no test_spec, no test_intent and no test_required: false. It holds it as 'missing test contract', so the next commit is not refused by check-ac-schema."
description: "scripts/ac_store/_approval_holds.py gains _test_contract_hold (reason 'missing test contract'), reusing the readiness gate's _has_test_contract. New AC ACD-2500b-2-ii with unit_tests/ac_store/test_acd_2500b_2_ii.py."
commits:
  - 0f348041d
breaking: false
---

## Entry

`approve_acs.py` could approve a leaf code requirement that carried no test contract at all:
no `test_spec`, no `test_intent` and no `test_required: false`. The only test-related hold
covered a requirement with test intent but no test design. The next commit was then refused by
`check-ac-schema` with "approved code AC must declare a test contract". On PR #1485 this
happened to five records at once.

The approval step now holds such a requirement at `reviewed` and reports it as
`missing test contract`, the same reason the implementation-readiness gate uses for the same
state. A requirement with test intent but no design is still reported as
`test design pending`, and docs requirements and L1s are not affected.

One disagreement remains: `check-ac-schema` also refuses `test_required: false` on an approved
leaf code requirement, while the readiness gate and the approval step accept it. That is
recorded on `ACD-2500b-2-ii` and left for a separate decision.
