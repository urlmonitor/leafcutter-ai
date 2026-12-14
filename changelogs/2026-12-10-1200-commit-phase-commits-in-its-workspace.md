---
title: "A build route's commit phase commits in its workspace, with the workspace's interpreter and the new test files"
date: "2026-12-10"
time: "12:00"
type: manual
components:
  - build_orchestration
  - git_vcs_operations
summary: "A finished DIAGraph ticket was stopped four times at the in-workflow commit phase by the route itself: the step ran in the main checkout and was refused policy_protected_branch, a project check ran under the system python and failed, comment headings lacked feedback-id lines, and the new test file was left out of the commit list. The shared commit step now takes --workspace DIR and runs the checks with the workspace's .venv first on PATH; commit.md runs the workspace's step with --workspace and its audit entry carries a feedback-id line; the sign-off block says the feedback-id line goes under every new heading; and both build routes name the test-writer's test files in the commit dispatch."
description: "BO-4500a-5-xi (new): templates/scripts/commit_changes.py (--workspace, with_project_interpreter); templates/agents/commit.md (workspace command, feedback-id in the audit entry, named new files belong in the list); templates/agents/_signoff_block.md (feedback-id line under each heading); templates/workflows-js/build-feature.js and build-ticket.js (commit dispatch names tests_written / existing_test_files); docs/reference/shared-commit-step.md; tests unit_tests/build_orchestration/test_bo4500a_5_xi_commit_in_workspace.py and unit_tests/workflows/test_bo4500a_5_xi_commit_names_new_tests.py."
commits:
breaking: false
---

## Entry

The commit phase of a build route could stop a finished ticket for reasons that had nothing to
do with the work: it committed in whatever checkout its shell started in, ran project checks
with the system interpreter, wrote ticket comments the feedback check refuses, and missed new
test files. It now commits in the workspace it was given, runs the checks with that
workspace's own interpreter, writes the feedback-id line, and commits the test files the
test-writer created.
