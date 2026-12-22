---
title: "Record already-merged work on main: ticket statuses, AC implemented_by, KI addenda, one recreated ticket"
date: '2026-12-21'
time: '17:00'
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "Tickets and records catch up with work that already merged: 10 of the 16 DK-400 E1 tickets (PR #1233) and BO-4300 ticket 18 (PR #1274) are done, BO-2500f-1 and BO-2500f-1-i name their implementing files (PR #1409), two build-pipeline known issues get their second occurrence, and the build-feature changelog ticket is recreated."
description: |
  Documentation and tickets only; no code changes.
  - EPIC-ABundledRequestThatRoutingTurnsAwayIs: 10 of the 16 sub-tickets go from todo to done
    (PR #1233, merge 9138bc338). Tickets 04, 09, 12, 14, 15 and 17 stay todo: their source ACs
    (DK-400a-3, c-1, c-2, c-3, a-5, c-4) are not done yet. Master_Plan.md is unchanged.
  - EPIC-EveryPieceOfSeparateWorkGetsItsWorkspace ticket 18 (epic PR runs green on CI) goes to
    done. Its work merged in PR #1274 (merge 1d7c61b94, 2026-10-22; commits 1eccb75c3, 0a5f57ade,
    fb09c867d).
  - BO-2500f-1 and BO-2500f-1-i: implemented_by now names the files from commit aa7083bbf
    (PR #1409). work_status stays in_progress, because both records wait for the done-gate PR
    (BO-2500f-4) and BO-2500f-1-i also waits for BO-3500c-2, as their notes say.
  - KI-BP-20260907-0940 (no orphan sweep) and KI-BP-20260914-build-crashes-on-a-cp1252-stdout
    record their second occurrence on 2026-09-16. These addenda were written then but never
    committed.
  - tickets/00_inbox/TICKET-20261002-BuildFeatureWritesChangelogEntry.md is recreated from the
    closed PR #1002. No ticket or AC on main covers a /build-feature changelog step yet.
commits: []
breaking: false
---
