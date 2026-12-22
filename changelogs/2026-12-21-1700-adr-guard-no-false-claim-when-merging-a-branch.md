---
title: "ADR number guard no longer calls a merged-in decision record 'already claimed'"
date: '2026-12-21'
time: '17:00'
type: fix
components:
  - commit_guardian
summary: "Merging a branch other than main that carries an ADR no longer blocks the commit with 'ADR-059 is already claimed'; a real second claimant of the same number is still refused."
description: |
  check_adr_collision.py only recognised files merged in from origin/main as imports. When a merge
  brought in an ADR from another remote branch, the file was judged authored here and collided with
  that same branch's in-flight copy, so the guard reported "ADR-059 is already claimed" against itself.
  A staged file identical to the one MERGE_HEAD carries (and absent from HEAD) is now the import; its
  number stays contested only when a different file (other path, or same path with a different
  content) claims it on origin/main, any remote branch, or HEAD. Imports still count toward
  duplicate-within-commit detection, and an unreadable MERGE_HEAD blocks (fail-closed). ReadFailure and
  the git wrapper moved to _adr_git.py; the new logic is in _adr_merge_import.py. Covered by
  GE-122a-1-ii; proof is unit_tests/commit_guardian/test_adr_merge_head_import.py (real Git merges).
commits: []
breaking: false
---
