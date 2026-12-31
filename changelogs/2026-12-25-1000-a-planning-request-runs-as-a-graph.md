---
title: "A planning request runs as a LangGraph route with a check, a gate and a stage save per author"
date: "2026-12-25"
time: "10:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Triage, classification and the authoring roles run as one graph; only model steps cost tokens, and nothing is saved before its gate."
description: "DK-900d-1. New kernel.graphs.plan_feature (start_planning_run, resume_planning_run, read_planning_state) over kernel.graphs.planning. Each author's output is checked, shown at a LangGraph interrupt and committed through the shared commit step. The run store gains step-run records (append_step_run, read_step_runs); runtime gains run opening, step recording, code steps, the run total and the run checkpoint."
breaking: false
---

## Entry

A planning request now runs as a graph: triage, classification, then each authoring role the request needs, followed by the store's checks, an approval gate and a commit of exactly the approved files on the authoring branch. Code steps and gates cost nothing; every step leaves a record of what it read and what it used.

It is library only. A decision given to `resume_planning_run` is not verified to come from a person, and there is no launcher command for it. A failed check stops the run with its findings and saves nothing. The business analyst takes one feature per run.

The check works in a copy of the workspace inside the run's folder, so it never writes into or deletes from the workspace. A gate marks each file as new or as changing a stored record; an approval is refused on another branch, or while a store file the gate did not list is changed. A plan the business analyst could not take (no such flow, too many steps for the feature) stops before an author is called. `continue_planning_run` continues a run after a failure or a killed process, repeating only the unfinished step; after a failed content check it asks the stage's author once more, with the findings. The final save generates in that copy too, so an edit made meanwhile is never committed. Line endings do not count as a change. Records the final approval holds back are named in the outcome and in the run's reason.
