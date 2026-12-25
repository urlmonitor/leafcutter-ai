---
title: "Atlas shows the runs of the project and what happened in each one"
date: "2026-12-24"
time: "11:55"
type: manual
components:
  - atlas_frontend
summary: "Atlas has a Runs page that lists every run with its state and what it waits for, and a page for each run with its history or steps, open question, workspaces and last change."
description: "Read-only pages /runs and /runs/<run-id>, fed by the project's run command (BO-4600a-1, -i, -iii, -iv, BO-4600g-3, -i, -iii). Until an install has the list and status commands (DK-900e-2), the pages say that the run list is unavailable."
breaking: false
---

## Entry

Atlas has a new page, Runs. It lists every run of the project with its name, state, times and what it waits for. Opening a run shows what happened in it so far or its steps, its open question in full, its workspaces and its last change. Each run has an address that can be shared.

The pages only read. A run whose record cannot be read is shown by name as unreadable, and a run list that cannot be read is reported as unavailable, never as an empty list.

The pages get their data from the run command's list and status operations. Until an install has them (DK-900e-2), Runs reports that the run list is unavailable.
