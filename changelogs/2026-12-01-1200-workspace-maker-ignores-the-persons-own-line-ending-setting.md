---
title: "The workspace maker checks files out the same way whatever the person's own line-ending setting says"
date: "2026-12-01"
time: "12:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "With core.autocrlf=true in the person's global git config, the maker's clone checked every file out with CRLF. The bootstrap build then rewrote the generated files with LF, so their size changed. git status trusts the cached size and listed thousands of files as modified, while git diff compares normalised content and listed none, so the restore step put nothing back. ensure refused VERIFY_FAILED (tree_clean) although nothing had really changed. The clone now sets core.autocrlf=input in its own config before anything is checked out, so a global or system setting cannot change the checked-out bytes."
description: "BO-4300c-1-iv (new L3 under BO-4300c-1). templates/scripts/worktree_ensure_steps.py clone_main_checkout passes -c core.autocrlf=input to git clone. New test test_global_autocrlf_true_still_yields_a_clean_ready_workspace in unit_tests/build_orchestration/test_bo_4300c_1_iv.py."
commits:
breaking: false
---

## Entry

People whose git is set to convert line endings (core.autocrlf=true, common on Windows and WSL)
could not get a workspace: the maker refused with "Not ready -- untrue of the workspace: tree_clean"
although nothing had changed. A new workspace now checks out files exactly as the project stores
them, whatever the person's own git settings say.
