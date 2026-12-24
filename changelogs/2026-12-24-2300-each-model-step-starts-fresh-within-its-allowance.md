---
title: "Each model step of a route starts fresh from recorded state, within its allowance"
date: "2026-12-24"
time: "23:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A model step sees only named keys of the run state and stops restartably, before the model is called, when that is over its allowance."
description: "DK-900b-2, DK-900b-2-i. New kernel.graphs.model_step (re-exported by kernel.graphs.runtime) with defaults in kernel/graphs/model_steps.json: 40,000 tokens per step. Usage gains cache_write_tokens and cache_read_tokens, NodeFailure gains allowance_tokens and measured_tokens; all four are left out when unknown."
breaking: false
---

## Entry

Every model step of a LangGraph route now starts through one function. Its starting context is built from the state keys the step names, so nothing of an earlier step's conversation is carried over. When that context is over the step's allowance the model is not called, nothing is trimmed, and the run records a restartable failure with the allowance and the measured size.

For Claude the size before the call is an estimate (bytes / 4 plus a configured overhead, 20,000 tokens, not measured). The model tier is recorded but not yet applied. No route graph or `resume` command uses this yet.
