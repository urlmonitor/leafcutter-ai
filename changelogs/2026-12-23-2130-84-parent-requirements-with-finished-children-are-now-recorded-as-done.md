---
title: 84 parent requirements with finished children are now recorded as done
date: "2026-12-23"
time: "21:30"
type: manual
components: 
  - ac_store
  - ux_prototyping
summary: "Parent requirements whose children are all done and proven no longer read as open."
description: "84 parent acceptance criteria (7 L0, 67 L1, 10 L2) were closed by mark_ac_done.py after their linked tests passed on Linux. Five done documentation records got the missing reason why they need no test. The status of four product-truth flows and the product-truth index were regenerated from the new state. BO-400b, BP-1100f, BO-2000b and BO-2000 stay open."
breaking: false
---

## Entry

84 parent requirements still read as open although everything beneath them was done and
proven. Each was closed by the regular tool after its linked tests passed. Five done
documentation records were missing the reason why they need no test; it is now recorded.

Four parents stay open on purpose: BO-400b, because the test for BO-400b-3 always skips
itself; BP-1100f, because four children are marked test-free without a reason; BO-2000b,
because it has six children and the limit is five; and its goal BO-2000.
