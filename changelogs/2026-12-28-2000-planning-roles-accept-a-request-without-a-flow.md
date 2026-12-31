---
title: "The business analyst takes a request without a flow, and the test designer fits its allowance"
date: "2026-12-28"
time: "20:00"
type: manual
components:
  - decision_kernel
summary: "A business-analyst assignment may name only a parent, and the test designer now leaves out mentioning tests instead of stopping when its context is too large."
description: "First two steps towards planning a request that has no product-truth flow (DK-900d-1-ii, DK-900d-1-iv). The planning run itself still refuses such a request until DK-900d-1-iii is built."
breaking: false
---

## Entry

**A business-analyst assignment without a flow (DK-900d-1-ii).** An assignment that names a parent L1 and none of `flow`, `nodes` and `mock_data` is now answered from the request, the parent, every stored requirement below it and every stored requirement the request names by id. Each new requirement is proposed as a draft L2 or L3 record with no flow or product-truth link. An assignment that names only one or two of the three is still refused, and one with a flow behaves as before. The draft and lint loop needs a flow and refuses an assignment without one before any model call.

The planning run still refuses a request without a flow (DK-900d-1-iii is not built), so this does not yet work from a planning request to saved records.

**The test designer's context (DK-900d-1-iv).** When the files for the test design are over the step's allowance, the tests that only mention a declared file are now left out, the largest first, until it fits. They are named to the designer as not supplied, and an answer that claims to have opened one is refused. Declared files and tests the records name are never left out.
