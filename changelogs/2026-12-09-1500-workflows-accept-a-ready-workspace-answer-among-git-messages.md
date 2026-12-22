---
title: "Workflows accept the workspace maker's ready answer even when git's own messages come with it"
date: "2026-12-09"
time: "15:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "/build-feature refused a successful workspace with 'no valid answer was received from the workspace maker (its output is not one JSON object)'. The agent that runs the maker relays stdout and stderr merged, and the maker's stderr held a 'fatal: not a git repository' line on every call plus the clone and build output of a new workspace. Both ends are fixed. The maker no longer relays the expected failure of its own probe of the project's parent folder. The WORKSPACE-ANSWER block reads the answer by the one-JSON-line rule, and every maker command appends the maker's stderr to <project>/.git/leafcutter-workspace-maker.log. A refusal names that log."
description: "BO-4300c-2-i (new): templates/scripts/worktree_git.py run_git(probe=True), used by worktree_layout.py layout_for and the --landing-root check; test unit_tests/build_orchestration/test_bo_4300c_2_i.py. BO-4300c-3-iii (new): templates/workflows-js/_shared/workspace-answer.js workspaceAcceptAnswer uses parseStepJson, makerLocation.log, makerCommand 2>> redirect, verify keeps it, rejections cite the log (stderr_log); plan-feature.js passes the maker location; test unit_tests/build_orchestration/test_bo_4300c_3_iii.py."
commits:
breaking: false
---

## Entry

Asking a workflow for a workspace could fail even though the workspace had been made, because
git's own messages arrived in the same text as the workspace maker's answer. The maker no longer
prints the harmless "not a git repository" line, and workflows now find the answer among any such
messages. The maker's messages are kept in a log file inside the project's `.git` folder, and a
refused workspace names that file.
