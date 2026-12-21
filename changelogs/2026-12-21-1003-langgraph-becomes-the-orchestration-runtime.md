---
title: "Architecture: LangGraph becomes the orchestration runtime, Atlas controls runs, routes migrate"
date: "2026-12-21"
time: "10:03"
type: manual
components:
  - build_orchestration
  - decision_kernel
  - atlas_frontend
summary: "Records the decision to run every Leafcutter route as a LangGraph graph with the Claude Code or Codex CLI doing the AI work, to answer runs from Atlas, and the order in which the existing routes move. Documentation only; no behaviour change."
description: "ADR-078 accepted with option C. New ADR-084 (runtime), ADR-085 (Atlas run control and person-only answers) and ADR-086 (migration order, parity, freeze, paused runs, one AC-driven build graph instead of the ticket build routes)."
commits:
breaking: false
---

## Entry

Leafcutter's routes will move off the Claude Code workflow engine onto LangGraph. Four
architecture records capture the decision:

- **ADR-078** is now accepted with option C: a standalone LangGraph graph, not the decision
  kernel's scheduler. Its four open questions are answered.
- **ADR-084** makes LangGraph the runtime for every route. A plain Python process runs each
  graph, and every AI step launches the Claude Code or Codex CLI. No AI model acts as the
  orchestrator.
- **ADR-085** makes Atlas the place to start, follow and answer runs. Only answers given
  through Atlas or an interactive terminal command count as a person's.
- **ADR-086** (proposed) sets the order in which routes move, the parity rule each must pass, a
  freeze on work that only the old engine needs, and what happens to paused runs. The three
  ticket build routes are not ported: one build graph, grown from the fast lane, builds from
  acceptance criteria directly.

Nothing is implemented yet. Each step is planned through acceptance criteria first.
