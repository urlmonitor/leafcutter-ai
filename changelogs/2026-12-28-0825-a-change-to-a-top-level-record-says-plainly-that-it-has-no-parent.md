---
title: A change to a top-level record says plainly that it has no parent
date: "2026-12-28"
time: "08:25"
type: manual
components: 
  - ac_store
summary: "A landed change to a top-level record now answers that it has no parent; where the parent cannot be determined, the answer says that instead."
description: "Fast-lane build of ACS-1800f-2 (branch fastlane/acs-1800f-2-second). Built acceptance criteria: ACS-1800f-2. Files modified: scripts/ac_store/_ac_record_answer.py, scripts/ac_store/ac_record.py, unit_tests/ac_store/test_acs1800f_2_top_level_parent_outcome.py."
breaking: false
---

## Entry

The AC-record writer now fills in the `parent` part of some `landed` answers. Before, it was always `null`.

- A top-level (level L0) record that names no parent answers `top_level`: it has no parent.
- A record below the top level that names no parent, and whose id gives none, answers `not_determinable`, with a sentence saying why.
- Both answers carry `outcome`, `id`, `path` and `reason`; `id` and `path` are `null`.
- `parent` stays `null` when the record names its parent or its id gives one. Looking that parent up (`found`) is not built yet, and `stage` stays an empty list.
