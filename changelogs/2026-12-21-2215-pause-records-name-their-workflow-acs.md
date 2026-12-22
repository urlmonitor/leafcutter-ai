---
title: "ACs: pause records name the workflow that wrote them"
date: "2026-12-21"
time: "22:15"
type: manual
components:
  - build_orchestration
summary: "Approved acceptance criteria for stamping every paused-run record with the workflow that wrote it (plan-feature or finalize) and for listing records per workflow, so a retiring JS route can name every remaining record by run id. Requirements only; no behaviour change yet."
description: "Adds BO-2300e-2, -2-i, -3, -4, -4-i, -4-ii and -4-iii under BO-2300e (readiness approved, priority high) and reopens BO-2300e from done to todo. Answers ADR-086 open question 4."
commits:
breaking: false
---

## Entry

Seven new acceptance criteria under BO-2300e ("A paused run waits reliably until you get back to it"),
approved with priority high. They answer ADR-086 open question 4: today a paused-run record has nothing
that says which workflow wrote it, so when a JS route retires (ADR-086 §8.2) nobody can list its
remaining records.

- **BO-2300e-2 / -3.** Every record plan-feature writes carries `"workflow": "plan-feature"`; every
  record finalize writes carries `"workflow": "finalize"`. The store (`scripts/pause_store.py`) stamps
  the field from a required argument; each JS writer passes one extra argument. The two must ship together.
- **BO-2300e-2-i.** The field survives every later rewrite of the same run's record.
- **BO-2300e-4 and children.** The store lists the records of one workflow by run id, each marked
  `recorded` or `classified by gate id`. Older records without the field are attributed by a fixed table
  of ten gate ids, which covers all eight records on disk today. Records whose gate id is in no table are
  reported as unclassified, unreadable files as unreadable, and a record's own field outranks the table.

BO-2300e is reopened from done to todo because it now has unfinished children.
