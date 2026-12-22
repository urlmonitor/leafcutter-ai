---
title: "ACs: three consistency fixes from the LangGraph AC review"
date: "2026-12-22"
time: "12:00"
type: manual
components:
  - build_orchestration
  - ac_driven_dev
summary: "Fixes three breaks a review of the LangGraph-migration ACs found: the pause-record workflow ACs could break finalize if built one at a time, two commit-migration ACs would have been built against ADR-086 §7.3, and 20 ACs sat on the dropped roadmap phase 2b. Requirements only; no behaviour change."
description: "BO-2300e-2 now also passes the workflow argument from finalize-feature.js and BO-2300e-3 depends on it. BO-4500a-5-i and BO-4500a-5-iii go from approved to reviewed and point at the tier-3 graph commit node. The 20 ACs on phase_acbuild_2b_ticket_demotion are retired (status deprecated)."
commits:
breaking: false
---

## Entry

A review of the acceptance criteria added for the LangGraph migration (ADR-084, ADR-085, ADR-086)
found three places where the store and the decisions disagreed. This change fixes all three.

- **Pause-record workflow field (BO-2300e-2, BO-2300e-3).** BO-2300e-2 makes the pause store's
  `workflow` argument required. Built alone, it left finalize's pause write failing, because the
  finalize call site belonged to BO-2300e-3, which was not in BO-2300e-2's build set. BO-2300e-2 now
  also adds the one argument to `finalize-feature.js`. BO-2300e-3 depends on BO-2300e-2 and keeps the
  tests that prove both finalize gates write `"workflow": "finalize"`.
- **Commit migrations for the fast lane and quick-fix (BO-4500a-5-i, BO-4500a-5-iii).** Both were
  approved and said to read the commit answer through the shared JS COMMIT-ANSWER block. ADR-086 §7.3
  forbids that: their criteria move to the commit node of the tier-3 graphs. Both go back to readiness
  reviewed until that node exists, and their requirements now say so.
- **Dropped phase 2b.** Phase 2b (ticket demotion) was dropped on 2026-12-21, but 20 ACs still
  pointed at it as live work: ACD-1600a and its five children, ACD-1800c and its six children,
  ACD-1900c-6, and ACD-1900g and its five children. They are retired with the store's existing
  retirement shape (status deprecated, req_status superseded, readiness reviewed, test_spec null),
  each with a dated banner and the reason. ACD-1600b-1, whose non-blocking expects_from names
  ACD-1600a-1, gets a note.
