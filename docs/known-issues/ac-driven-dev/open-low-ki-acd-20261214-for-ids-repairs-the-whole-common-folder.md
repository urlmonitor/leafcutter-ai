---
title: "KI-ACD-20261214-for-ids-repairs-the-whole-common-folder — requirement_rule_check.py --for-ids checks, and with a before-state repairs, every record in the ids' deepest common folder, so naming two records rewrote about 400"
description: "medium — --for-ids resolves to common_location() (requirement_rule_check.py:169-175), _load_scope loads that whole folder (:308), and _apply_repairs writes every repair it finds (:265-288, run at :346) whenever --before-ref is given. Two ids that share only their component folder put the whole component in scope. DIAGraph's --for-ids INF-121a-6,INF-121b-1 --before-ref HEAD rewrote about 400 of 659 infrastructure records (components and covered_by back-fills) on 2026-12-14."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - ac_driven_dev
related_docs:
  - docs/known-issues/ac-driven-dev.md
  - docs/known-issues/README.md
  - docs/known-issues/ac-store/open-low-ki-acs-20261025-test-design-rule-check-demotes-approved-records.md
  - docs/reference/requirement-rule-check.md
---

# KI-ACD-20261214-for-ids-repairs-the-whole-common-folder — `--for-ids` writes to records that were not named

> Index: [ac-driven-dev.md](../ac-driven-dev.md).
> Filename severity is the three-level index bucket (`low`); the
> original grading is the `**Severity:**` line below.

- **Severity:** medium. The writes are working-tree edits and `git restore` undoes them. But a
  person or agent that names two records does not expect a diff across hundreds, and a commit
  made straight after would carry back-fills and component changes nobody reviewed.
- **Status:** open, no AC.
- **Occurrences:** 1 (DIAGraph, a check of two INF-121 records, 2026-12-14). · **First seen:**
  2026-12-14 · **Last seen:** 2026-12-14
- **Where:** `scripts/ac_store/requirement_rule_check.py` `_resolve_folder` (`:157-181`; the
  `--for-ids` branch at `:169-175`), `_load_scope` (`:305-315`; `load_folder` at `:308`),
  `_apply_repairs` (`:265-288`), `run_check` (`:346`). Deployed under
  `.leafcutter/scripts/ac_store/` with the same line numbers. Verified on origin/main
  `3324a5d54`.

## Mechanism

1. `--for-ids A,B` sets `ctx.folder = common_location(store_root, ids, index)` (`:172-174`).
   This is the deepest folder that contains every named record. For records in different
   feature folders of one component, that is the component folder. In a flat component, where
   records sit directly in the component folder, it is the component folder even for one id.
2. `_load_scope` calls `load_folder(ctx.folder, ...)` (`:308`), so every record under that
   folder is checked, not just the named ones. The ids decide only where the folder is.
3. With `--before-ref` or `--before-snapshot`, `run_check` calls `_apply_repairs` on every pass-1
   finding (`:346`). The repairing families (`covered_by` back-links, `components`, `readiness`)
   write to any record in scope that needs one, including records that were not named.
4. The reference doc says this in one line: "`--for-ids` — Check the deepest common folder of
   those records" (`docs/reference/requirement-rule-check.md:58`). It does not warn that the
   repair also covers the whole folder. Its CLI example
   (`--stage approval --for-ids ACD-2500a-1,ACD-2500a-2 --before-ref HEAD`, `:49`) is exactly the
   shape that set this off.
5. `--changed-since` does not have this problem. It scopes to changed files and lists the files
   it touched in `records_to_commit`. `--for-ids` gives no such list.

## Seen (DIAGraph, 2026-12-14)

```
requirement_rule_check.py --for-ids INF-121a-6,INF-121b-1 --before-ref HEAD   (plus a --stage)
```

DIAGraph's infrastructure component is flat: INF-121a-6 and INF-121b-1 both sit directly in
`docs/acceptance-criteria/infrastructure/`. So the common folder was the whole component
(659 records). A single id would have given the same scope. The run rewrote about 400 records,
mostly `components` normalisations and `covered_by` back-fills. None of them was part of the
INF-121 work. `git restore` undid it. The session did not record which `--stage` value was
passed. The repairs come from families that do not depend on it.

## Fix direction

- Check and repair only the named records. Keep reading the rest of the folder as context
  (`ctx.sibling`), as `--changed-since` already does for unchanged parents. If a repair would
  land on a record that was not named, for example a parent's back-link, report it in a
  `records_to_commit` list as `--changed-since` does.
- Or, if the folder-wide check is intended, keep it read-only outside the named ids. A repair
  for an unnamed record becomes `needs a decision`, as it already does when no before-state is
  given.
- Either way, say it in the reference table, and change the `:49` example to `--changed-since`
  until the behaviour changes.

**Related.** KI-ACS-20261025 (a later stage's check rewrites `readiness` on records it did not
change; a different family, but the same pattern: a check's repairs reach further than the
caller meant).
