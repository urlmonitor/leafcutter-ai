---
title: "Every install carries what the graph runs need, and a build that would leave something out fails"
date: "2026-12-25"
time: "01:00"
type: manual
components:
  - build_pipeline
  - decision_kernel
summary: "Installs now hold the saved-state store access and the interaction core; a missing run file or a drifted run engine pin fails the build by name."
description: "DK-900g-1, DK-900g-1-i, DK-900g-1-ii. New build phase build_graph_runs_runtime with the explicit GRAPH_RUN_FILES list; a preflight guard names every file the carried set reads but does not hold, and every graph pin that differs from requirements-dev.txt. requirements-standalone-graph.txt now pins langgraph-checkpoint-sqlite 3.1.1. The closure analysis now sees module constants built with Path.with_name."
breaking: false
---

## Entry

The graph runs need modules and data files in every install. They are now listed one by one in `scripts/build_phases_graph_runs.py`, and the build checks before writing anything that no listed file reads a module or a data file the list lacks. A new run module or data file is added there as one line.

The pins of `langgraph` and `langgraph-checkpoint-sqlite` in the shipped requirements file must equal those in `requirements-dev.txt`, or the build fails and names both versions.

The interaction ledger, the file artifact store and the other modules the two lazy packages export on demand are not installed. The per-step usage measurement and the channel proof are not built yet.
