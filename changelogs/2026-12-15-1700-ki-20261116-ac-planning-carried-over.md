---
title: "AC planning for the KI-20261116 issues carried into the store"
date: "2026-12-15"
time: "17:00"
type: manual
components:
  - feedback_collector
  - guardrail_engine
summary: "Adds the acceptance criteria planned for three November known issues (stale sink declaration, it-po missing from the feedback writer lists, and GE-126/GE-120 dry-run truthfulness), carried over unchanged from the abandoned ac/ki-20261116-feedback-and-dryrun workspace. No code changed."
description: "New ACs: INF-500d-4-xi, INF-500d-4-xii, INF-100c-5-vi, INF-100c-5-vii, GE-120e-2-ii, GE-126a-1-i, -ia, -ib, -ib1..-ib4, -ic, -id, GE-126a-4-i. Parents GE-120e-2, GE-126a-1, GE-126a-4, INF-100c, INF-100c-5, INF-100c-5-iii and INF-500d-4 gain the back-links and amendments from that planning; INF-100c-5 and INF-500d-4 go back to work_status todo because they gain todo children. Most new records are still readiness draft and await approval."
commits:
breaking: false
---

## Entry

The acceptance criteria planned in November for three known issues were stuck in a workspace
that was never pushed. They are now in the store, unchanged: the sink location query should
refuse a stale log-root declaration, the it-po agent should be allowed to submit feedback, and
the GE-126 and GE-120 checks should answer truthfully in a dry run. Nothing is built yet, and
most of the new records still wait for approval.
