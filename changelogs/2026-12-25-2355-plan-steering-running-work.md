---
title: "Planned: steer work while it runs"
date: "2026-12-25"
time: "23:55"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Approved requirements for giving input, sending work back, testing a spot again and questions between agents in graph runs."
description: "DK-1200, BO-4700f. 52 requirements with test design, the feedback flow with sample data and mockup, ADR-084 Amendment 3 and ADR-085 Amendment 2. Planning only."
breaking: false
---

## Entry

Planning only, no behaviour changes yet. The requirements describe how a person, a chat session or an agent can give input to a graph run at any time, send a finished step's work back with feedback, and have one spot tested again. Agents can ask each other. After three rounds on one matter the person decides.

Feedback never counts as an approval. An approval that lies after the step sent back is asked for again. All of this applies to graph runs, not to the older fast lane. In planning runs, agents can not yet ask each other or send work back to each other; that gets a requirement of its own.
