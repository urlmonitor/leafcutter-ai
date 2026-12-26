---
title: "The fast lane reports a failed parent closing, and the child cap works on Windows"
date: "2026-12-26"
time: "15:00"
type: manual
components:
  - ac_driven_dev
  - build_orchestration
  - commit_guardian
summary: "The fast-lane result has a new field parents_error. The hook that limits children per requirement now also checks commits made on Windows."
description: "ACD-600c-3-ii and ACS-100c-1-i. Resolves KI-CG-20261221-ac-limits-path-separator-blind-on-windows."
breaking: false
---

## Entry

- **Fast lane:** when closing finished parents fails, the result names the error in
  `parents_error`. Before, it looked as if there were no finished parents. The run still succeeds.
- **Child cap on Windows:** `check-ac-tree-limits` compared Windows paths with git paths, never
  found a match and passed everything. It now checks commits on Windows as it does on Linux.
- When the hook checks none of the staged requirement files, it says so.

On Windows, a commit that touches an overcrowded parent can now be refused locally. CI already
refused it before.
