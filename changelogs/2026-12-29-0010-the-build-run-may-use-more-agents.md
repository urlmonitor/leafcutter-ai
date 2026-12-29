---
title: "The build run may use front-end and documentation agents, and will find its files itself"
date: "2026-12-29"
time: "00:10"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Requirements and decision amendments that let the LangGraph build run hand work to more agents than python-coder. Nothing is built yet."
description: "ADR-086 and ADR-035 are amended for the build run only: a closed list of producers, refusal by name, and documentation pages checked by a script and the reviewer. New requirements: BO-3500e and DK-900b-6."
breaking: false
---

## Entry

Until now the LangGraph build run could only build Python. This entry records the decision and the requirements for more; the code follows separately.

- The requirement names the agent that builds it. An agent the run cannot use is refused by name before anything is paid for; there is no fallback to `python-coder`.
- Front-end work gets vitest tests and a type check. How-to and reference pages are checked by a script and the existing reviewer instead of tests.
- The build run is to find the files a requirement needs itself. The list from planning becomes a hint.
- The fast lane keeps its own list of agents.
