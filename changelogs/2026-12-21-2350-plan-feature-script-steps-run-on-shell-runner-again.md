---
title: plan-feature script steps run on shell-runner again
date: "2026-12-21"
time: "23:50"
type: manual
components: 
  - build_orchestration
summary: "plan-feature rule checks, design pre-pass, approval holds and approval no longer abort runs: each is one plain python command dispatched to shell-runner (ADR-070)."
description: "worktree-agent started refusing plan-feature script steps, so every stage-end rule check failed closed and runs aborted at the IT-PO stage. templates/workflows-js/plan-feature.js now builds one plain python \"<abs path>\" command per script step and dispatches it to shell-runner; scriptStepAgentId is removed and store paths are quoted. An empty or refused reply still fails the stage closed. plan-feature.js and the dual-engine dispatch test were condensed for the file-size ratchet without behaviour change."
commits: 
  - "5670875aa"
breaking: false
---

## Entry
