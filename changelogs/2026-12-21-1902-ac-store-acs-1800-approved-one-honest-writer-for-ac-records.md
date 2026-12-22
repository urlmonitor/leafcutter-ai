---
title: "AC store: ACS-1800 approved, one honest writer for AC records"
date: "2026-12-21"
time: "19:02"
type: manual
components: 
  - ac_store
summary: "Adds the approved ACS-1800 requirement tree (54 records, priority high) for one hardened writer that sets one field of one AC record by id: byte-exact, atomic, re-parse verified, authority-checked, naming the parent for staging and giving one JSON answer. It writes work_status done only on its own passing done-proof verdict. Requirements only; no code."
description: "New docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ (L0 ACS-1800, L1 ACS-1800a..g, 46 L2/L3). Authored through plan-feature stages PO, BA, IT PO, test design and an IT PO handback, then approved."
breaking: false
---

## Entry

Today at least eight tools write AC records, each in its own way. Some round-trip the
whole file through yaml.dump, some guess line endings, some write non-atomically, and
some set `work_status: done` with no proof. ACS-1800 specifies the one writer that
replaces them all (ADR-078 §1.3, ADR-086 §4).

- One field of one record, by id. Every other byte stays as it was: column-0 lists, and
  each line's own ending.
- Atomic: the change lands whole, or the file is byte-identical to before.
- The answer comes from re-reading the file after the write, not from what was intended.
- Protected fields change only with a signed grant.
- `done` is written only when the writer's own done-proof check passes. No flag or
  option skips it.
- Every caller gets one JSON answer, which names the parent record to stage.

The tree is approved with priority high. This change adds requirements only, no code.
Building ACS-1800g-2 waits until a grant issuer exists; the sequencing note on g-2
records this.
