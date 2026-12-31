---
title: "Atlas read-only MVP: requirements and build order"
description: "The 14 acceptance criteria of the first Atlas work dashboard, in build order, with what each one adds, what comes later and what must be set up."
type: explanation
status: draft
created: '2026-12-23'
last_updated: '2026-12-23'
components: [atlas_frontend, decision_kernel, build_orchestration]
---

# Atlas read-only MVP: requirements and build order

A person opens Atlas, sees every kernel decision run with its state and what it waits for, and opens a run to read what has happened in it. The MVP only reads: it starts, answers, cancels and restarts nothing.

It shows kernel decision runs first because they are the only runs on LangGraph today. Planning and build runs appear in the same list once they run on LangGraph.

The scope was decided by the user on 2026-12-23. The acceptance criteria hold the requirements; this list only says which ones belong to the MVP and in which order to build them.

## Build order

Every record needs only records above it. None of them needs the start, answer or restart command.

| # | Record | What it adds | Needs |
|---|---|---|---|
| 1 | DK-900e-2 | One run list and status for the whole project, with six states | none |
| 2 | DK-900e-2-ii | A run that cannot be read is named, never left out | DK-900e-2 |
| 3 | DK-900e-2-iv (new) | Name, what a decision run waits for, times and history | DK-900e-2 |
| 4 | BO-4600f-1 | Name, progress and waiting line for each entry | DK-900e-2 |
| 5 | BO-4600f-1-iii | An unreadable run carries no zeros in place of unknown values | BO-4600f-1, DK-900e-2-ii |
| 6 | BO-4600f-3 | The workspaces a run uses | DK-900e-2 |
| 7 | BO-4600g-2 | Who or what changed the state last, when and why | DK-900e-2 |
| 8 | BO-4600a-1 | The Atlas run screen | DK-900e-2 |
| 9 | BO-4600a-1-iii | A list that cannot be read never looks like "no runs" | BO-4600a-1 |
| 10 | BO-4600a-1-i | An unreadable run is visible on the screen | BO-4600a-1, DK-900e-2-ii |
| 11 | BO-4600a-1-iv (new) | The row of a decision run | BO-4600a-1, DK-900e-2-iv |
| 12 | BO-4600g-3 | Opening a run, at an address that can be shared | BO-4600a-1, BO-4600f-1, BO-4600f-3, BO-4600g-2 |
| 13 | BO-4600g-3-iii (new) | History and open question of a decision run | BO-4600g-3, DK-900e-2-iv |
| 14 | BO-4600g-3-i | An unknown run and a run without a workspace | BO-4600g-3, BO-4600g-3-iii |

Building one record by its id does not build the whole MVP. For example, BO-4600g-3 brings its prerequisites but not BO-4600a-1-i. Work through the list. Building a parent record by id can also bring in child records that are not on this list, such as BO-4600g-3-ii.

## Decisions behind the scope

- **History instead of steps.** A decision run records events and has no fixed number of steps, so Atlas shows its history. The mockups and mock data still show a step count for these runs.
- **No place to answer.** While an install has no terminal answer command, the status names no place to answer and says so.
- **Partial results.** A decision that ends with a partial result reads "failed", with the reason it recorded.

## To set up when the MVP is built

New decision runs are stored in the kernel's own checkout today, where the list does not look. Set `LEAFCUTTER_KERNEL_RUN_ROOT` to the project's log root (`debugging/logs`) so that new runs are stored in its `runs` folder.

The four runs recorded before that do not appear in the list. One of them, `run-ab6e57fbfbfa4984`, still waits for a person and can only be continued with the old setting.

## Next, not in the MVP

- **Rest of stage 1:**
  - Nested parts of a run and their counts: BO-4600g-1, BO-4600g-1-i, BO-4600g-1-ii, BO-4600g-4, BO-4600g-4-i, BO-4600f-1-i, BO-4600f-1-ii.
  - The failed step with its cause and remedy: BO-4600g-3-ii.
  - The larger overview with priority: BO-4600f-2, BO-4600f-2-i, BO-4600f-2-ii, BO-4600f-4.
  - A notice when the extra run index is unavailable: BO-4600a-1-ii.
  - The how-to for the run screen: BO-4600g-5.
- **Stage 2:** answering questions and approving pull requests in Atlas.
- **Stage 3:** cost, pausing, archiving, changing priority and the catalogue of workflows.
