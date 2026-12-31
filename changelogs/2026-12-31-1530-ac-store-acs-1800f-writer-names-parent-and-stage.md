---
title: "AC store: the AC record writer names the record's parent and the files to stage (ACS-1800f)"
date: "2026-12-31"
time: "15:30"
type: manual
components:
  - ac_store
summary: "A landed or already_set answer from the AC record writer now names the record's parent as found, top_level or not_determinable, and a landed answer lists the files the commit step stages: the record, then the parent when found. An explicit parent field wins over the id-derived parent and a missing one never falls back to it. The writer still runs no git. ACS-1800f is done."
description: "Changes to scripts/ac_store/_ac_record_answer.py (parent_object, stage_list) and ac_record.py; new ACS-1800f test files with frozen KM-ADM-005 and KM-ADM-100a fixtures, and two tests in main's test_acs1800f_2_top_level_parent_outcome.py updated to the full behaviour; docs/reference/ac-record-writer.md describes the parent and stage parts in place of the placeholders; new c3-048 sequence diagram of one change from request to staging, linked from phantom-done-prevention.md."
breaking: false
---

## Entry

Sixth slice of the one trusted AC record writer (ACS-1800).

**The answer names the parent (ACS-1800f-1, f-1-i, f-2, f-3).** A `landed` or
`already_set` answer carries `parent: {outcome, id, path, reason}`; other answers carry
`null`.

- The parent id is the record's explicit `parent` field when set, otherwise
  `ac_parent_id.derive_parent_id`, the store's one derivation. No private copy.
- `found`: the parent's file is located; `path` is store-relative.
- `top_level`: no parent id and the record is `L0`.
- `not_determinable`: no parent id below `L0` or with no `level` (a bare id such as
  ACD-1401), or the parent's record is missing. A missing explicit parent is named in
  the reason and never replaced by the id-derived one.

**The answer lists what to stage (ACS-1800f-4).** A `landed` answer's `stage` holds the
repository-relative record path, then the parent's path when the parent was found.
`already_set` and every refusal carry `[]`. The writer never runs `git add` or
`git commit` and never writes the parent.

**Merged with the parallel ACS-1800f-2 build.** Main had built a subset of ACS-1800f-2
(`parent_report`, 2026-12-28) that answered `parent: null` wherever ACS-1800f-1 would name
a parent. `parent_object` replaces it. Its `top_level` reason (null) and its
one-sentence `not_determinable` reason are kept, as is computing the parent from the
record as it will be. Two of its tests that pinned `parent: null` for an explicit parent
and for an id-derived parent with no record now pin `not_determinable` naming that parent.

**Docs (ACS-1800f-5).** The c3-048 sequence diagram draws one change from request to
staging in the order the code runs, every refusal leaving as an answer, the writer as the
only party that writes and the commit step as the only party that stages. The reference
now documents the parent and stage parts.

Proof:

- The fast-lane green and coverage gate for ACS-1800f-1, f-1-i, f-2, f-3 and f-4.
- The wrong-version gate with no survivors: 5 wrong versions for f-1/f-4 (including
  adding `git add` and `git commit`), 6 for f-1-i/f-2/f-3, and a re-run of f-1's two
  after the explicit-parent change.
- Real frozen records (KM-ADM-005, KM-ADM-100a, ACS-1800, ACD-1401, ACS-1100a-4-i), LF
  and CRLF.

Not in this change: the commit step (`commit_step_parents.parent_candidates`) still
derives parents from the id only and does not read the writer's `stage` list. For a
record whose explicit parent differs from its id-derived one it would stage the
id-derived parent as well. Migrating callers to hand `stage` on is ACS-1800g.
