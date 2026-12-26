---
title: "The run list names each run, shows its progress and ranks it"
date: "2026-12-25"
time: "23:55"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "The run list gives each run a readable name, its progress, what it waits for and its priority, the same for every caller."
description: "BO-4600f-1, -1-iii, -2, -2-i and -2-ii. Planning and build runs record subject, step list, criteria ids, branch and workspace folder; the list reads priority from committed criteria and orders unfinished runs. The status answer gives the whole open failure, with resume_command beside it, the step list and the current step."
breaking: false
---

## Entry

The run list now says for each planning and build run what it is about ("Plan: ...", "Build: ..."), how many of its steps are finished, whom it waits for and at which step, and how urgent it is. The priority is the highest one among the run's requirements as committed on its branch (read in the run's own workspace while it exists, else in the main checkout, else on the main line), and unfinished runs are listed highest first, then by start. A run without requirements reads "none"; one whose requirements cannot be read reads "unknown" with the reason. Reading the list starts nothing and changes no file. An older install that shares the run folder reads the new run records as corrupt. Runs recorded before this change are still listed; an older planning or build run reads "unknown" priority because it did not record its requirements.

Change for callers of the status answer: `resume_command` moved out of `failure` and is now a field of its own beside it. A planning or build run without a recorded subject is named by its run id. It also gives `current_step_id` and, for a run with a recorded step list, that list as `step_list`; `steps` stays the step records.
