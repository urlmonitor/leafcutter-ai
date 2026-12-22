---
title: "KI-KM-20261222-fast-lane-routes-the-shared-knowledge-backlog-into-any-branch — the fast lane's knowledge-routing step stages every not-yet-routed record in the install's shared knowledge log into whichever branch commits next, so other sessions' learnings land in an unrelated PR"
description: "medium (design) — completion_routing_cli.py stage (called from fast-lane-ship.js:1708-1724) reads the whole shared sink, not the run's own records. In wf_7d736c0d-ece (BO-4500c-2), 2026-12-22, it read 103 records and wrote 2, both other sessions' learnings unrelated to the work: a raw unheaded line appended to docs/conventions/adr-numbering.md and a new PROJECT_CONTEXT.md in the write-c4-diagram template skill, a file that ships to consumers. The PR reviewer flagged both as scope creep; the author dropped them by hand, so the records stay unrouted. This is the INF-700a design, not a code defect."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - knowledge_system
  - build_orchestration
related_docs:
  - docs/known-issues/knowledge-management.md
  - docs/known-issues/README.md
  - docs/architecture/components/knowledge-system.md
---

# KI-KM-20261222-fast-lane-routes-the-shared-knowledge-backlog-into-any-branch — routing is not scoped to the run

> **Why this register.** `scripts/knowledge/` belongs to `knowledge_system` (docs/components.json),
> which has no register of its own; the harvester's other entries (`KI-KM-011`,
> `KI-KM-20261008-harvest-state-default-is-cwd-relative`) are filed here. `components:` names
> `build_orchestration` too, because the step runs inside the fast lane.
> Index: [knowledge-management.md](../knowledge-management.md).

- **Severity:** medium. Design issue, not a code defect. Nothing is lost or corrupted, but every
  fast-lane PR can carry unrelated content, including template files that would ship to consumers,
  and the clean-up is manual.
- **Status:** open, no AC. Behaviour is as designed by INF-700a (INF-700a-5: one state file per
  install, shared with ordinary harvester runs).
- **Occurrences:** 1. `wf_7d736c0d-ece`, `BO-4500c-2`.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (`origin/main` `e50387fe0`):
  - `templates/workflows-js/fast-lane-ship.js:1703-1724` — `completion_routing_cli.py stage
    --working-dir <worktree>`; the returned `manifest` is staged by name into the commit.
  - `scripts/knowledge/completion_routing_cli.py:119-130` — sink from the build-time declaration,
    state beside the sink: the install's shared log, not this run's records.

## Symptom

In the BO-4500c-2 run the step read 103 records and wrote 2. Neither came from the run:

- a raw line with no heading, appended to the end of `docs/conventions/adr-numbering.md`;
- a new `PROJECT_CONTEXT.md` in the `write-c4-diagram` template skill, a file that ships to
  consumers.

Both rode the fast-lane commit. The PR reviewer flagged them as scope creep, and the author removed
them by hand. Because `stage` marks nothing routed and the commit no longer carries them, the two
records stay unrouted and the next branch to commit picks them up again.

## Detection

A fast-lane PR whose diff has files outside the AC's declared files, listed in the knowledge-routing
step's `manifest`. `completion_routing_cli.py waiting` shows the shared backlog size.

## Workaround

Drop the files from the PR by hand. The records remain in the backlog.

## Open question

Which of these the fix should be:

1. **Scope routing to the run.** `stage` routes only records emitted by this run (for example,
   records whose run or work key matches), and leaves the rest for their own sessions.
2. **Route the shared backlog separately.** Completion workflows stop routing other sessions'
   records, and the backlog is routed through its own dedicated PR (a scheduled or on-demand step).

Either way, a record whose destination is under `templates/` needs a review before it ships.

**Pattern:** a step that writes into the current unit of work from a source shared by every unit of
work.
