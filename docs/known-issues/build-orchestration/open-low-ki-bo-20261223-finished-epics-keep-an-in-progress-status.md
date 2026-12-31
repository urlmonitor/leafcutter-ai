---
title: "KI-BO-20261223-finished-epics-keep-an-in-progress-status — 15 files under tickets/99_done still say status: in_progress, 12 of them epic master plans"
description: "low — moving an epic to 99_done does not close the status in its master plan, so anything that reads the status counts finished work as running."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260925-prioritize-py-treats-in-progress-and-blocked-as-ready.md
---

# KI-BO-20261223-finished-epics-keep-an-in-progress-status — 15 files under tickets/99_done still say status: in_progress, 12 of them epic master plans

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).

- **Severity:** low. Nothing is built twice because of it, but a status count is wrong: 127 ticket
  files say `in_progress`, and at least these 15 are finished.
- **Status:** open. No AC.
- **Occurrences:** 1 sweep of `origin/main` `67a2f73af` (2026-12-23), 15 files
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-23
- **Where:** 12 `Master_Plan.md` files, plus three sub-tickets:
  `EPIC-ConsolidatedOutputRoot/01_adr_output_layout.md`,
  `EPIC-FeedbackPortability/01_TICKET-20260608-INF-100c-1-i.md` and
  `EPIC-FeedbackPortability/03_TICKET-20260608-INF-100c-3-i.md`.

## Detection

```bash
git grep -lE '^status: *"?in_progress' -- tickets/99_done
```

## Mechanism

Folder and status are two records of the same fact. Which step moved these files without closing
the status was not traced. How many of the other 112 `in_progress` files are stale was not checked.

## Workaround

Treat a file under `99_done/` as finished, whatever its status says.

## Fix direction

- Close the 15 files with the single status writer (`set_ticket_status.py`) after checking each one.
- Refuse a move to `99_done/` while the status is open, or fail a check that finds one.
