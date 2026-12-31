---
title: The business analyst gives each outcome of a requirement a line of its own
date: "2026-12-31"
time: "11:43"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: A planning run drafts one line and one test intent per outcome, so that each outcome gets its own test.
description: "Builds DK-900b-2-x. Files modified: kernel/standalone_agent/ba/clauses.py, kernel/standalone_agent/ba/claude.py, kernel/standalone_agent/ba/records.py, kernel/standalone_agent/ba/scripted.py, scripts/build_phases_standalone_agent.py, scripts/build_phases_graph_runs.py."
breaking: false
---

## Entry

A planning run drafted a requirement with about nine results in one sentence, and all of them shared one test intent. The analyst could only give them as one text. It now gives a list, with a flow and without one: the first outcome becomes the Then line, each further one an And line, and each line gets its own test intent. The prompt says what one outcome is. An answer in any other form is refused; code never splits a sentence. A paused run with an old draft can draft it again.
