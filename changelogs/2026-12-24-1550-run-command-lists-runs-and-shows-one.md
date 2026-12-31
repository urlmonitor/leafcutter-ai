---
title: "The run command lists the project's runs and shows one run"
date: "2026-12-24"
time: "15:50"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "leafcutter list and leafcutter status <run-id> read every run from its own records and give each its state and workspaces."
description: "New package kernel/graphs with the run command surface (DK-900e-2, BO-4600f-3). It starts no step, calls no model and needs no LangGraph. Runs are read from the project's operational log root."
breaking: false
---

## Entry

`leafcutter list` answers with every run of the project, `leafcutter status <run-id>` with one run: its state, the question it waits on, where to answer, and the workspaces it uses with the state the workspace maker gives. An agent session, Atlas and a terminal get the same answer.

Both commands look in the project's operational log root. The decision kernel still writes its runs to its own folder unless `LEAFCUTTER_KERNEL_RUN_ROOT` names that log root, so without this setting the list is empty although decision runs exist.

Workspaces appear once the graph runner records them. No runner does yet.
