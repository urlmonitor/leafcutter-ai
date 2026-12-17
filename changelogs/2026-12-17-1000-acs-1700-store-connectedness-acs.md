---
title: "AC store: ACS-1700 (every agreed requirement on the plan), reconciled with ACS-1400"
date: "2026-12-17"
time: "10:00"
type: manual
components:
  - ac_store
summary: "Adds the August ACS-1700 store-connectedness tree, reconciled with ACS-1400 so the store has one specification for parent-child links. The overlapping parent-link half (ACS-1700a) is retired into ACS-1400, which gains 14 new detail records. ACS-1700 keeps the plan side: every approved feature is claimed by a roadmap phase, reported first and blocked only once earned. Store records only, no code change; every record stays draft."
description: "docs/acceptance-criteria/ac-store/ACS-1700-store-connectedness/ (new tree plus README.md) and ACS-1400-complete-child-links/. ACS-1700a and its children are superseded by ACS-1400a/b/c records. ACS-1700d is narrowed to the plan-side backlog. New: ACS-1400a-2-i, a-2-ii, a-5-i, b-1-ii, b-1-iii, b-2-i, b-3-i, b-4-i, c-1-ii, c-1-iii, c-1-iv; ACS-1700b-4-i, c-1-ii, c-1-iii. Changed in ACS-1400: the L0, b, c, a-2, a-5, b-1, b-2, b-3, b-4, c-1, c-4. ACS-1400b-2-i records the user's decision that a live child under a retired parent is an advisory that never blocks."
commits:
breaking: false
---

## Entry

The store-connectedness requirements written in August are now in the store, reconciled with the
ACS-1400 child-link requirements already on main.

The two trees overlapped on the parent-link half: finding records whose parent is missing or
does not list them, and repairing them. That half now lives only in ACS-1400, which gained the
details ACS-1700 had and ACS-1400 lacked. Those are four-digit ids, unreadable records, a reporting
fallback, partial adjudication, and reading each record once. The ACS-1700 versions stay in the
store as superseded records.

ACS-1700 keeps what is new. Every approved feature must be claimed by a roadmap phase, and the
existing unclaimed backlog gets a reviewed plan-side clean-up. Both follow ACS-1400's approach:
report first, block only once the backlog is cleared.

Every record is still `draft`. Several open questions are recorded in the records' notes for
decision before approval.
