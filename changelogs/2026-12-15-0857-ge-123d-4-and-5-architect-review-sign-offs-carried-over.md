---
title: "GE-123d-4 and GE-123d-5 carry their architect-review sign-offs"
date: "2026-12-15"
time: "08:57"
type: manual
components:
  - commit_guardian
  - security_scanner
summary: "The architect-review notes written on 2026-08-31 for GE-123d-4 and GE-123d-5 sat uncommitted in an old EPIC-SuppressionNarrowsNeverDisables worktree. Each was checked against main's current records and code and still holds: check_secrets.py is the one edit surface (291 lines, _PROSE_FILE_PREFIXES / _is_prose_exempt / _filter_prose_findings unchanged since before the epic), components.json still places security_scanner inside commit_guardian, and GE-123d-2 is still todo, so the -4 note's flag that its location fix sits on GE-123d-2's lists still applies. Both tickets now record architect-review as signed_off with the original comment. The GE-123d-3 note was not carried over: it classifies the ticket by a files_touched entry (the commit-guardian known-issues register) that the AC record disowned on 2026-09-01, and it tells the coder to edit that register."
description: "Ticket-only change: tickets/00_inbox/epics/EPIC-SuppressionNarrowsNeverDisables/24_TICKET-20260831-GE-123d-4.md and 27_TICKET-20260831-GE-123d-5.md — agents.architect-review signed_off, Sign-offs checkbox ticked, review comment and Escalation block appended verbatim from the old worktree. No code, AC record or test changed."
commits:
breaking: false
---

## Entry

The architecture reviews for two GE-123d tickets (source and configuration never inherit the
prose exemption, and every exemption is announced without echoing the value) are now on
main. Both reviews were re-checked against the current code first. The review for the third
ticket, GE-123d-3, was dropped. It pointed the coder at a document that the requirement now
says must not be edited.
