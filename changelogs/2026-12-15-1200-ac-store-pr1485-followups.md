---
title: "AC store: unknown coverage tag alone does not refuse a commit, figures field gets a docs AC, population wording corrected"
date: "2026-12-15"
time: "12:00"
type: manual
components:
  - ac_store
summary: "Follow-ups to #1485. ACS-1300b-5 now decides that a commit whose only finding is a coverage tag naming an unknown record goes ahead, while a missing link is still refused. New ACS-1100e-2 asks that the figures record field is documented in the AC schema reference. ACS-1100 and ACS-1100a-4-ii no longer call TQ-400 and KM-ADM-005 one population. Store records only, no code change."
description: "Changed: docs/acceptance-criteria/ac-store/ACS-1300-trustworthy-coverage-links/ACS-1300b-5.yaml (new criteria clause, readiness back to draft, it_requirements and test_spec pin both exit cases); docs/acceptance-criteria/ac-store/ACS-1100-honest-coverage-answers/ACS-1100.yaml and ACS-1100a-4-ii.yaml (population wording; ACS-1100a-4-ii's real-pair test now expects the two records not to be paired); ACS-1100e.yaml (covered_by gains ACS-1100e-2); ACS-1100e-1.yaml (notes). New: ACS-1100e-2.yaml (draft, change_target docs)."
commits:
breaking: false
---

## Entry

Three decisions taken after #1485 merged are now in the store.

- `ACS-1300b-5`: a commit whose only finding is a coverage tag naming a record that does not
  exist goes ahead, with the unknown record reported. A commit that also carries a missing
  link is still refused for the missing link, with unchanged wording. The criteria changed, so
  the record is back to `draft` and needs approving again.
- `ACS-1100e-2` (new, `draft`): `docs/reference/ac-schema.md` documents the `figures` field
  that `ACS-1100a-4` adds: its item keys, which are required, how the population name pairs
  figures, and one example record that every schema gate accepts and refuses once
  `population` is removed. It edits the same file as `ACS-1100e-1`, so the two are built in
  one ticket or one after the other.
- `TQ-400` and `KM-ADM-005` count different populations: done L2/L3 records against every
  done record (1823 against 1911 on one snapshot). `ACS-1100` and `ACS-1100a-4-ii` said they
  were one population; both now say otherwise, and `ACS-1100a-4-ii`'s real-artifact test now
  expects the pair not to be reported as contested.
