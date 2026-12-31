---
title: The documentation map keeps one order on every operating system
date: "2026-12-23"
time: "0100"
type: manual
components:
  - knowledge_management
  - documentation_system
summary: "generate_doc_index.py sorts by case-sensitive path segments, so Windows no longer re-orders docs/INDEX.md (KM-300b-1)."
description: "Windows path objects compare case-insensitively, so every build or refresh on Windows re-ordered the Linux-generated docs/INDEX.md and left it modified. The generator now sorts by the repo-relative path's segments, case-sensitive, and states that rule in its module docstring."
breaking: false
---

## Entry

`docs/INDEX.md` entries now appear in the same order on Windows and Linux.
