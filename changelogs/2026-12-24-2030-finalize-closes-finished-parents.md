---
title: "Finalize closes finished parents together with their last child"
date: "2026-12-24"
time: "20:30"
type: manual
components:
  - ac_driven_dev
  - build_orchestration
summary: "The closure question of finalize also lists the parent requirements that close with the branch's own records, and closes them in the same commit."
description: "ACD-600c-4 and ACD-600c-4-i. finalize_closable_set.py asks the shared parent roll-up for the forecast and again when it closes. The report names the parents that stay open and why."
breaking: false
---

## Entry

When finalize asks which records to close, the list now also holds each parent requirement whose
last open child is in the list. It is marked as a parent and names the record it closes with.

- After approval, the ticket, its requirement and the parents are closed in one commit before the
  merge.
- Each parent is judged again when it is closed. If its child stays open after all, the parent
  stays open too, and the report names the child.
- No parent outside the approved list is changed. The report names those that stay open.

Judging parents runs their children's tests. If that takes longer than 9 minutes, or if a record
or code file is not committed yet, finalize goes on without the parents and says so in the list.
`close_finished_parents.py` can close them later.
