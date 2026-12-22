---
title: "KI-ACS-20261021-hold-report-releases-code-records-without-tests — the approval-hold report releases a code record with no test contract (test_required false, or no test_spec at all), which the commit-time schema check then refuses once it is approved"
description: "medium — APPROVAL_HOLD_CHECKS (scripts/ac_store/_approval_holds.py) holds only test design pending, reference file pending and file finding undecided. check-ac-schema (_ac_schema_validators.py, validate_test_contract) refuses an approved code AC that has test_required false, or that has neither a test_spec nor test_required false. approve_acs.py therefore approves records that cannot be committed, and its --dry-run reports them as approvable. Hit 2026-10-21 on ACD-2500c-2-ii and ACD-2500e-1-ii (test_required false) and 2026-12-14 on BP-900i-1..5 (no test_spec). Also seen: on Windows approve_acs.py writes CRLF line endings."
type: reference
category: reference
status: active
created: '2026-10-21'
last_updated: '2026-12-14'
components:
  - ac_store
related_docs:
  - docs/known-issues/ac-store.md
  - docs/known-issues/README.md
---

# KI-ACS-20261021-hold-report-releases-code-records-without-tests — the gate approves what the commit refuses

> Filed 2026-10-21 during the EPIC-RightJobRightAgent follow-up epic's final gate. Index: [ac-store.md](../ac-store.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Nothing wrong lands, because the commit refuses it. But the gate tells the
  user that records are approvable when they are not, and the approval has to be undone by hand.
- **Status:** open, no AC.
- **Occurrences:** 2 · **First seen:** 2026-10-21 · **Last seen:** 2026-12-14
- **Where:** `scripts/ac_store/_approval_holds.py` (`APPROVAL_HOLD_CHECKS`), versus
  `templates/scripts/commit_guardian/_ac_schema_validators.py` (`validate_test_contract`, from L582:
  both the "test_required: false on a code AC" refusal and the "approved code AC must declare a test
  contract" refusal).

## What happened

The approval-hold report released all 31 records of the follow-up epic, none held. After
`approve_acs.py --ac` set them to approved, check-ac-schema refused two of them:
ACD-2500c-2-ii and ACD-2500e-1-ii. Both are python-coder records with `test_required: false`. They were
taken out of the commit, given `test_required: true` and a test design, and approved afterwards.

### Second occurrence, 2026-12-14: no test_spec at all (PR #1483)

Six draft records re-landed from an old branch (BP-900i and BP-900i-1..5) had never had an IT-PO
pass, so the five L2 code records carried no `test_spec` and no `test_required`. Neither form of
the hold report caught it:

- `approve_acs.py --ids BP-900i,BP-900i-1,...,BP-900i-5 --priority high --dry-run --json` printed
  `{"approved": [all six], "held": [], ...}`.
- After the approval was written, `validate_ac_schema.py` on BP-900i-1 still printed
  `OK: ... is valid.` (that half is
  KI-ACS-20260907-the-validator-everyone-runs-is-weaker-than-the-gate-that-blocks).

The real approval run then wrote `readiness: approved` to all six, and the commit was refused by
check-ac-schema on BP-900i-1..5: "approved code AC must declare a test contract — add a non-empty
test_spec". It landed only after an IT-PO pass added a `test_spec` to each.

This is the same rule as the first occurrence, through its other branch. A hold covering only
`test_required: false` would not have caught it.

## Fix direction

- Add a hold to `APPROVAL_HOLD_CHECKS` that runs check-ac-schema's own `validate_test_contract` on
  the record as it would be once approved, with a reason that is a member of HOLD_REASONS. Calling
  the gate's function, not re-implementing one branch of it, covers both occurrences (test_required
  false, and no test contract at all) and keeps the two from drifting apart.
- Separately: on Windows, `approve_acs.py` rewrote each file with CRLF line endings. Git normalised
  them on add, but the write should keep the file's own line endings.
