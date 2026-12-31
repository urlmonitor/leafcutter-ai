---
title: The business analyst of a planning run is given the shape of its answer
date: "2026-12-31"
time: "08:21"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: A planning run no longer stops at the business analyst because its paid answer lacks a key.
description: "Builds DK-900b-2-viii. Files modified: kernel/standalone_agent/ba/claude.py, kernel/standalone_agent/ba/records.py, docs/architecture/adrs/amendments/ADR-084/amendment-4-answer-shape-by-schema.md."
breaking: false
---

## Entry

A planning run stopped twice at the business analyst, because its answer lacked one key in every entry. Claude is now given the shape of the analyst's answer, as the other planning and build steps already do, with a flow and without one. An answer of the wrong shape is corrected inside the same call, and our own checks still refuse what does not fit; nothing is filled in. An entry that names the parent itself as its place now counts as directly below the parent.
