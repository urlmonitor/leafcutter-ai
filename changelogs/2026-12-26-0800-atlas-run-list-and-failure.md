---
title: "Atlas: the run list shows progress and priority, and a failed run says why"
date: "2026-12-26"
time: "08:00"
type: manual
components:
  - atlas_frontend
  - build_orchestration
summary: "Each run row shows its place, priority, progress, workspaces and branch. The run page shows the steps and, for a failed run, the cause and remedy."
description: "BO-4600f-4, BO-4600g-3, BO-4600g-3-ii. Read-only. Finished runs have their own section; missing values read as unknown or are left out."
breaking: false
---

## Entry

On /runs you now see for each run how far it is, whom it waits for, how important it is and which workspaces it uses. The order is the one the run command gives. Finished runs and unreadable runs stand apart. The page says that it lists runs and is not the plan board.

A run's page shows its steps with the one it is at. A failed run also shows the step, the cause, the provider where known, the remedy in full and whether it can be restarted. There is no restart button.

The separate section for finished runs, the place in the list, the progress per run and the step list need the newer run command.

A value the run command does not give is not made up: there is no step count or bar, and the priority reads unknown.
