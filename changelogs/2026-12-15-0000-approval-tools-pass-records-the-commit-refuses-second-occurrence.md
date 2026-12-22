---
title: "Known issues: the approval tools pass records the commit refuses, seen again"
date: "2026-12-15"
time: "00:00"
type: manual
components:
  - ac_store
summary: "Records a second occurrence on two existing ac-store known issues instead of filing a duplicate. approve_acs.py --dry-run and validate_ac_schema.py both passed five approved code ACs with no test_spec (BP-900i-1..5, PR #1483), and check-ac-schema then refused the commit."
description: "KI-ACS-20261021-hold-report-releases-code-records-without-tests: Occurrences 1 -> 2, title and description widened from test_required false to any missing test contract, a second-occurrence section, and a fix direction that calls the gate's own validate_test_contract. KI-ACS-20260907-the-validator-everyone-runs-is-weaker-than-the-gate-that-blocks: Occurrences 1 -> 2, the current call site of validate_test_contract, and a second-occurrence paragraph. ac-store.md index row and last_updated refreshed. No code changed."
commits:
breaking: false
---

## Entry

Two tools you run before committing acceptance criteria said five approved records were
fine, and the commit check then refused them. The approval tool's dry run listed all of them
as approvable, and the schema validator called them valid. Both miss the commit check's rule
that an approved code criterion must say what tests it needs. Both gaps were already
recorded as known issues; this adds the second time each was seen, and widens the
approval-tool entry so its fix covers a missing test list as well as an explicit "no tests".
