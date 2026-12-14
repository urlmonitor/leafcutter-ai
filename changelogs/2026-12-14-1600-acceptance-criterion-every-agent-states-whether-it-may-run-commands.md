---
title: "Acceptance criterion: every agent states whether it may run commands"
date: "2026-12-14"
time: "16:00"
type: manual
components:
  - agent_registry
  - build_orchestration
summary: "Adds AR-200c, a draft L1 under AR-200: every agent registry entry states whether the agent may run commands, so absence is never left to interpretation. Today 5 of 63 entries declare permits_shell. Re-filed from PR #971, whose other two criteria (BO-3200f, BO-3200g) are covered on main by ADR-070 and BO-4300a-1-ia."
description: "New docs/acceptance-criteria/agent-registry/AR-200-capability-matches-obligation/AR-200c.yaml (readiness: draft); AR-200 covered_by gains AR-200c; KI-BO-20260901-1620's Status line names AR-200c and BO-4300a-1-ia. No code changed."
commits:
breaking: false
---

## Entry

A new draft acceptance criterion, AR-200c, asks that every agent in the registry say
whether it may run commands. Only 5 of the 63 entries say so today. For the other 58 the
field is simply missing, and a reader cannot tell "never decided" from "decided no". The
workflow check added by BO-4300a-1-ia already treats a missing field as "not permitted";
AR-200c is about making the registry itself say so plainly. It awaits approval.
