---
title: "A leaf code requirement marked test_required: false is held at approval and not dispatched"
date: "2026-12-15"
time: "19:00"
type: manual
components:
  - ac_store
  - ac_driven_dev
summary: "The approval step and the implementation-readiness gate no longer accept test_required: false as a test contract on a leaf code requirement, so they agree with check-ac-schema, which already refused it at commit."
description: "scripts/ac_store/_impl_readiness_gate.py: _has_test_contract counts test_required: false only on a record that is not leaf code; _is_code_leaf moved here from _approval_holds.py. scripts/ac_store/_approval_holds.py imports it. New AC ACD-2500b-2-iii with unit_tests/ac_store/test_acd_2500b_2_iii.py; parent ACD-2500b-2 covered_by updated. unit_tests/ac_store/test_acd_2500d_2_i.py code-leaf fixtures carry a test_spec instead of test_required: false."
commits:
breaking: false
---

## Entry

Until now three gates disagreed about a leaf code requirement marked `test_required: false`.
`check-ac-schema` refused it at commit ("a code AC always needs tests"). The approval step and the
implementation-readiness gate accepted it, so a record could be approved and dispatched and then
refused on its next commit.

The commit rule wins. Both gates now report such a record as `missing test contract`. A prompt or
docs leaf by a non-coder agent, or a composite, marked `test_required: false` is still accepted.
