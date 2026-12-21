---
title: "Known issue: pre-commit and CI done-proof gates judge composite children differently"
date: "2026-12-17"
time: "09:00"
type: manual
components:
  - ac_store
summary: "Records KI-ACS-20261217-composite-child-status-precommit-vs-ci. The pre-commit gate requires every live child of a done composite to be done and fails closed on a child id that does not resolve. The CI gate ignores the children's work_status and skips such ids. Documentation only, no code change."
description: "docs/known-issues/ac-store/open-low-ki-acs-20261217-composite-child-status-precommit-vs-ci.md (new) and the docs/known-issues/ac-store.md index (count and table row). Found by reading _done_proof_composite.py while checking whether TQ-400f should be carried over."
commits:
breaking: false
---

## Entry

A new known issue in the AC store register. The two gates that decide whether a composite
requirement may be marked done use different rules for its children. The commit-time gate
refuses a done composite while any live child is unfinished, and it refuses a child id that names
no record. The CI gate checks only that each child has a passing test, and it skips ids it cannot
find. It was found by reading the code and has not yet been reproduced with a fixture. The entry
names both code paths and a fixture that would pin them to one verdict.
