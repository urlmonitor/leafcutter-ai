---
title: "GE-129 session-hook liveness ACs, ADR-045 and tickets 10-16 re-landed from PR #847"
date: "2026-12-14"
time: "12:00"
type: manual
components:
  - commit_guardian
  - precommit_hooks
summary: "The GE-129 acceptance criteria (9 records, all todo), ADR-045 and their tickets 10-16 existed only on the branch of PR #847. They are brought onto current main. The PR's own runner check_negative_controls.py and its tests are not carried: GE-120f-1 was built separately on main as check_negative_control_liveness.py. The tickets, the Master_Plan and ADR-045 now name that runner, and ADR-045 records where the built runner differs from its decisions."
description: "The GE-129 feature folder in the guardrail-engine AC store (GE-129, GE-129a and its seven leaves); ADR-045 (runner renamed, implementation-status section, related_code updated); the ADR index row; tickets 10 to 16 of the epic (files_touched renamed) and its Master_Plan (rows 10 to 16). Docs and tickets only, no code change."
commits:
breaking: false
---

## Entry

The acceptance criteria that extend the negative-control liveness run to the editor's
session hooks (GE-129), the decision record behind that run (ADR-045) and the seven tickets
that implement GE-129a are now on main. Before, they existed only on an old unmerged
branch. Every criterion stays `todo`. The tickets and the ADR name the runner that main
actually has, `check_negative_control_liveness.py`. The ADR lists where that runner does not
yet do what the ADR decides.
