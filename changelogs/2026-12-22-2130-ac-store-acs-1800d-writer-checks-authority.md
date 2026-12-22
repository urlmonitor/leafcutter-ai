---
title: "AC store: the AC record writer changes guarded fields only with the right authority (ACS-1800d)"
date: "2026-12-22"
time: "21:30"
type: manual
components:
  - ac_store
summary: "The AC record writer now reads a protected-field list (config/ac_record_protected_fields.json) and refuses a change to a requirement-defining field, or readiness set to approved, unless the request carries a signed grant from the accepted role and channel; nothing else unlocks it. Built for ACS-1800d-1 to -4, now done. The AC-governance hook tests, skipped since the hook gained a sibling helper module, run again, and ACS-400a/b are recorded done on their evidence."
description: "New scripts/ac_store/_ac_record_authority.py and config/ac_record_protected_fields.json (added to the AC-store core config deploy list); changes to ac_record.py and _ac_record_guard.py; ACS-1800d test files, a review-gap test file and a test-owned seam runner. Older writer tests that used title or readiness as an example now sign a grant; the shared install copy carries the protected-field list. test_check_ac_governance.py import path fixed. ACS-400a, ACS-400b and eight of their leaves marked done; the ac-lifecycle flow's govern branch moves to in_progress."
breaking: false
---

## Entry

Fourth slice of the one trusted AC record writer (ACS-1800). The writer:

- Reads which fields are protected, and what each needs, from one list in the
  install, `config/ac_record_protected_fields.json`. It obeys whatever the list says.
  A missing, unreadable, malformed or empty list makes it answer `internal_error`
  before touching any record.
- Refuses a change to `criteria`, `title`, `req_status`, `depends_on`,
  `test_required` or `test_rationale` unless the request carries a grant signed
  with the install's answer key, issued to a requirement-defining role over an
  accepted channel, for this record, field and current requirement content, and
  valid now for at most 24 hours.
- Refuses `readiness: approved` unless the grant records a person's approval over
  the atlas or terminal channel. Other readiness values need no grant.
- Answers `refused_no_authority` naming the field and what it needs, and leaves the
  file byte-identical. A role string, a dict that declares a human actor, an
  environment variable, or a missing answer key never unlocks a field. The check
  runs on inserted keys as well as replaced ones.

The `work_status: done` entry is in the list, but its done-proof check is ACS-1800e.

Also in this change: `unit_tests/commit_guardian/test_check_ac_governance.py`
loaded the governance hook without the hook's folder on the import path, so 23 of
its 24 tests were skipped and the import check was masked as an expected failure.
They run and pass again, and ACS-400a, ACS-400b and their leaves a-1, a-2, a-3,
a-3-i, b-1, b-2, b-3 and b-3-i were marked done through the coverage-gated
`mark_done`.

Proof: the fast-lane green and coverage gate for ACS-1800d-1 to -4, and the
wrong-version gate, which caught all 18 named wrong versions after three tests were
strengthened.

Not in this change: deploying the writer modules into consumer installs (ACS-1800c-3)
and the done-proof gate (ACS-1800e), which come together in the next slice.
