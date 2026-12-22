---
title: "AC parent derivation stops inventing parents for compound-prefix ids (ACS-800d-5)"
date: "2026-12-14"
time: "15:00"
type: manual
components:
  - ac_store
summary: "derive_parent_id now treats a family qualifier such as KM-KQS-001's 'KQS' as part of the prefix, and accepts sub-levels ending in a digit (BP-800a2). Both shapes are allowed by config/ac_store_schema.json. The three copies of the routine (ac_parent_id.py, check_ac_limits.py, scan_ac_store.py) were changed together. Fixes KI-KM-007."
description: "ACS-800d-5. derive_parent_id only knew the single-prefix root PREFIX-NNN, so KM-KQS-001 fell through to 'strip the last segment' and produced the parent KM-KQS, which is not an id. KM-ADM-100a gave KM-ADM. As a result the parent/child hooks never fired for the KM-ADM, KM-DBF, KM-KGS, KM-KQS and KM-VIS families (KI-KM-007). The root and alpha-sublevel patterns now take an optional all-caps family qualifier and an optional trailing digit run after the sub-level letters. ac_parent_id.py, the inline copy in templates/scripts/commit_guardian/check_ac_limits.py and the private copy in scripts/ac_store/scan_ac_store.py were changed together, and a parity test asserts they return the same parent for every case. A real-store test asserts that no record in docs/acceptance-criteria/ derives a parent that could never be a well-formed id. No id was renamed. ADR-008 gets a status note that config/ac_store_schema.json, not its quoted regex, is the id rule. Salvaged from an unmerged August worktree."
commits:
breaking: false
---

## Entry

The routine that works out where an acceptance criterion sits in the tree was
inventing parents. It read `KM-KQS-001` as a child of `KM-KQS`, a record that
never existed, so the hooks that check parents and children silently skipped
every knowledge-management family with a two-part prefix. The schema has
accepted those ids all along. The routine now reads them as the schema does,
in all three places that copy it, and no id had to be renamed.
