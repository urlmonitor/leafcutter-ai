---
title: "The planning-role tests no longer fail on any day but 2026-12-24"
date: "2026-12-25"
time: "02:30"
type: manual
components:
  - decision_kernel
  - testing_quality
summary: "Three tests compared the business-analyst's records with a fixed digest that contained the day they were written."
description: "DK-700a-5-x. unit_tests/standalone_agent/planning_roles/_planning_checks.py removed 'created' before hashing but left product_truth[].asof, which carries the same day. The test now checks that both dates agree and sets asof to a fixed day. No product code changed."
breaking: false
---

## Entry

The digest that proves the business-analyst still writes the same records included one date that changes every day, so the check failed from 2026-12-25 on. The test now sets that date to a fixed day before comparing.
