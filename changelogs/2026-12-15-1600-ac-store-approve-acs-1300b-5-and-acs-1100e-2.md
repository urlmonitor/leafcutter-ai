---
title: "AC store: ACS-1300b-5 and ACS-1100e-2 approved"
date: "2026-12-15"
time: "16:00"
type: manual
components:
  - ac_store
summary: "ACS-1300b-5 (an unknown coverage tag alone does not refuse a commit) and ACS-1100e-2 (document the figures record field) are approved for building. Store records only, no code change."
description: "docs/acceptance-criteria/ac-store/ACS-1300-trustworthy-coverage-links/ACS-1300b-5.yaml and docs/acceptance-criteria/ac-store/ACS-1100-honest-coverage-answers/ACS-1100e-2.yaml: readiness draft -> approved with an approve_acs amended_by entry (approve_acs, 2026-12-15, priority medium unchanged)."
commits:
breaking: false
---

## Entry

The two records that #1495 returned to draft are approved again.

- `ACS-1300b-5`: a commit whose only finding is a coverage tag naming an unknown record goes
  ahead with the record reported; a missing link in the same commit is still refused.
- `ACS-1100e-2`: `docs/reference/ac-schema.md` documents the `figures` record field.

Both were approved with `approve_acs.py --ids`, which held neither.
