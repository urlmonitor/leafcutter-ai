---
title: "AC store: the AC record writer writes durably under a per-record lock (ACS-1800b)"
date: "2026-12-22"
time: "11:48"
type: manual
components:
  - ac_store
summary: "Adds scripts/ac_store/_ac_record_guard.py: the AC record writer now writes a temporary copy beside the record, syncs it, checks the candidate, compares the record with what it read, and swaps it in with os.replace, all under an exclusive per-record lock with a stated wait limit. Built for ACS-1800b-1..4 and their -i constraints, now done."
description: "New guard module, changes to ac_record.py and _ac_record_text.py, the ACS-1800b test files, a test-owned seam runner for the pause-point tests, and two *_via_writer.py copies of the BO-2400e-3 regression tests run against the writer. ACS-1800b-3 amended: the lock lives in a per-user cache directory that no temporary-directory setting can move."
breaking: false
---

## Entry

Second slice of the one trusted AC record writer (ACS-1800). The writer:

- Writes the changed record to a dot-prefixed `.tmp` copy in the record's own directory,
  syncs it, and swaps it in with `os.replace`. A crash or a full disk leaves the record
  as it was and no stray copy behind; stale copies from an earlier crash are removed.
- Checks the candidate before the swap: it loads, the changed field holds the requested
  value, and every other field loads equal. Only the changed field is judged against the
  schema, so an old unrelated fault in a record does not block a change. A record that
  does not load is refused untouched.
- Holds an exclusive per-record lock while it reads, builds and swaps. The lock file sits
  under the user's cache directory (`~/.cache/leafcutter/ac-record-locks`, or
  `LOCALAPPDATA` on Windows) and is named from a hash of the record's absolute path, so
  two runs with different `TMPDIR` values still contend for the same lock. A second
  writer waits up to `--wait-limit` seconds and then answers `refused_busy`.
- Compares the record with the bytes it read just before the swap. If another tool
  changed it, the writer answers `refused_changed_after_read` and leaves that tool's
  edit in place.
- Reads the record back after the swap and reports what is on disk.

Not in this change: an honest answer when the read-back after the swap fails (ACS-1800c),
authority (ACS-1800d), done-proof (ACS-1800e), parent naming (ACS-1800f) and switching
the existing writers over (ACS-1800g).
