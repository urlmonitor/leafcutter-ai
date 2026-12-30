---
title: "Requirements for putting automated work in the order you want"
date: "2026-12-30"
time: "22:30"
type: manual
components:
  - build_orchestration
  - atlas_frontend
summary: "Nine requirements say how you put runs and planned work in order on the run board or in the terminal, and how work that has to come first stands first by itself. Nothing is built yet."
description: "Adds BO-4900 with BO-4900a (your own order) and BO-4900b (what has to come first). ADR-085 Amendment 4 allows changing the order on the board without a paired browser. BO-4600f-4 and its test now forbid only controls for the priority. No product code changes."
breaking: false
---

## Entry

Unfinished runs stand by priority today, and nearly every priority is the same. The new requirements let you set the order yourself.

- You move runs and planned work on the board or in the terminal. Critical work goes to the front by itself, until you move it.
- What an entry needs always stands before it, and the board names it. You can also say yourself that one thing comes before another.
- An agent can ask what to start next and propose a place, but it changes no order.
- Moving on the board needs no paired browser. Starting, answering, cancelling and continuing runs still do.

The run screen looks the same until the first of these requirements is built.
