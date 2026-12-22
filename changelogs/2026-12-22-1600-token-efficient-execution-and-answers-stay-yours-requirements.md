---
title: Requirements for token-efficient graph execution and the kernel answer channel
date: "2026-12-22"
time: "16:00"
type: manual
components: 
  - decision_kernel
summary: "Approved requirements (priority high) for token-efficient execution on LangGraph (DK-900) and for answers that stay with the person who gives them (DK-1000), plus ADR-084 Amendment 2 and the matching product-truth mock data."
description: "Adds the DK-900 tree (resume from checkpoint instead of restart, code nodes that call no model, per-node token usage against the session baseline, run state in SQLite visible across worktrees, install shipping) and the DK-1000 tree (one pointer and a blocking wait in the kernel skill, `leafcutter answer` continues the run, confirm-before-cancel, project run storage with a one-time take-over, channel switch-on with deny rules). Records ADR-084 Amendment 2 (run state stays in SQLite; Neo4j is a derived run index; the checkpointer sits behind one port), renumbered from 1 because main's node-failure amendment merged first. Extends the standalone-agent-runner mock data to version 6 with RunCheckpoint, GraphRun, GraphNodeRun and NodeTokenUsage. Also carries a Known Issue for the commit step's long path list. Requirements only; no implementation."
commits: 
  - "4669eb2d2"
breaking: false
---

## Entry
