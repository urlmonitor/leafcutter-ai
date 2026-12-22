---
title: "AC store: the AC record writer reports what is on disk and never raises (ACS-1800c, part 1)"
date: "2026-12-22"
time: "16:42"
type: manual
components:
  - ac_store
summary: "The AC record writer now reads the whole record back after the swap, under the lock, and answers with the values on disk; a mismatch or a failed read-back is reported as not_landed_read_back_mismatch naming the differing fields, with no rollback. No record fault escapes as an exception. Built for ACS-1800c-1, -1-i and -2-i, now done; ACS-1800c-2 and -3 now depend on ACS-1800d and ACS-1800e."
description: "Changes to scripts/ac_store/ac_record.py and _ac_record_text.py, the ACS-1800c test files, a review-gap test file, a test-owned seam runner, and a *_via_writer.py copy of the KI-BO-023 regression tests run against the writer. ACS-1800c-2 and -3 amended (depends_on only, user decision): two of their requests need the authority and done gates built in ACS-1800d and ACS-1800e."
breaking: false
---

## Entry

Third slice of the one trusted AC record writer (ACS-1800). The writer:

- Reads the whole record back from disk after the swap, while it still holds the
  per-record lock, and compares it with the change it made.
- Answers with `value_before` and `value_after` as read from disk, never the value it
  was asked to write.
- Answers `not_landed_read_back_mismatch` when anything on disk differs from the change
  it made, naming the fields in `differing_fields`, or when the record was replaced but
  could not be read back. The file is left as found; nothing is rolled back.
- Refuses a record that does not load, including one that parses but fails to build
  (for example an impossible date) and an empty or broken file named for the id, as
  `refused_unreadable_record` with the cause. No such fault escapes as an exception,
  and the command never prints a traceback.

Proof: the fast-lane green and coverage gate for ACS-1800c-1, -1-i and -2-i, and the
wrong-version gate, which caught all 10 named wrong versions.

Not in this change: the closed outcome set and the module/command parity with the
writer deployed into consumer installs (ACS-1800c-2, -3), which need the authority
(ACS-1800d) and done-proof (ACS-1800e) gates first, and the reference and how-to
documents (ACS-1800c-4, -5).
