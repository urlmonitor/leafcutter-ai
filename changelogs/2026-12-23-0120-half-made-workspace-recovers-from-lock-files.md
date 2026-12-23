---
title: A half-made workspace recovers from left-over git lock files
date: "2026-12-23"
time: "0120"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "The workspace maker removes stale ref locks in a half-made workspace before fetching (BO-4300d-2-iv)."
description: "A git step killed part way left .lock files under the workspace's .git/refs, so every later request for the same work answered FETCH_FAILED. The maker now removes ref locks and packed-refs.lock inside a new or half-made workspace before the hub fetch. Ready workspaces and the main copy are not touched."
breaking: false
---

## Entry

Asking again for a half-made workspace now finishes it even when an interrupted git step left lock files behind.
