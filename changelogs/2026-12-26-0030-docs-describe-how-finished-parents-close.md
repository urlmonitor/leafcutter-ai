---
title: "The docs describe how finished parent requirements close"
date: "2026-12-26"
time: "00:30"
type: manual
components:
  - ac_driven_dev
  - build_orchestration
summary: "The fast-lane and finalize guides now explain when a finished parent closes by itself, when it stays open, and how to close one by hand."
description: "Documentation for ACD-600c-1 to ACD-600c-5. ACD-600c itself is recorded as done, closed with close_finished_parents.py after all five children were proven."
breaking: false
---

## Entry

- **Fast lane:** the guide and the sequence diagram show that finished parents close in the same
  commit as their last child, and what to do when the time limit is reached.
- **Finalize:** the guide, the architecture page and the recorded flow show that parents appear in
  the closure question and close only after a person confirms.
- **By hand:** the done-proof guide has the commands to find and close finished parents, and what
  each reason for an open parent means.
- The Python-only option `exclude_structural_parent` moved from the fast-lane guide to its own
  reference page.
- The fast-lane sequence diagram now sits under the AC-driven pipeline diagram, one level above it.
- The parent requirement ACD-600c is recorded as done.
