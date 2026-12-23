---
title: Ask the project graph with one command
date: "2026-12-23"
time: "1700"
type: manual
components:
  - knowledge_management
  - skills_system
summary: "One command answers which tests cover an AC, which ADRs govern a component, what depends on an AC and what sits below it, as readable text and as the graph-query skill (KM-400g)."
description: "Adds python -m knowledge ask {tests|adrs|dependents|tree} <id>, the deployed launcher graph_ask.py and the portable graph-query skill. No request file and no environment variables are needed. An answer names the project version behind it and how far that is behind the local origin/main; an unknown id, a wrong kind of record, a cut list and an unreachable graph each get their own message. On Windows, connections to a hosted graph also trust certifi's public authorities, with certificate and host name checks unchanged, which also applies to the existing knowledge commands and the kernel's graph backend. The JSON retrieve command keeps its contract; ADR records in it now also carry their authored status. certifi is added to knowledge/requirements-neo4j.txt."
breaking: false
---

## Entry

Run `python <output root>/scripts/graph_ask.py tests <AC id>` (or `adrs`, `dependents`, `tree`) from the project's top
folder. The `graph-query` skill tells agents when and how to use it.
