---
title: "Known issue filed: the workspace maker builds the install from HEAD, not from the work in the workspace"
date: "2026-12-14"
time: "19:00"
type: manual
components:
  - build_orchestration
  - build_pipeline
  - worktree_manager
summary: "A new known issue, KI-BO-20261214-ensure-builds-the-install-from-head-not-the-work, records that asking the workspace maker again for a workspace with uncommitted template edits answers ok and prints Up-to-date while the install lacks the edits, so the drift check refuses the next commit. KI-BP-015 gains a seventh occurrence: the test-runner card is stale against its template, so every build adds one row to it."
description: "docs/known-issues/build-orchestration/open-low-ki-bo-20261214-ensure-builds-the-install-from-head-not-the-work.md and the build-orchestration.md index row and counts; docs/known-issues/build-pipeline/open-low-ki-bp-015.md (occurrence 7). Docs only."
commits:
breaking: false
---

## Entry

Two defects of the workspace maker's rebuild are now recorded in the known-issues registers.

The maker sets a workspace's uncommitted changes aside before it rebuilds the install, so the
install is built from committed templates. Reproduced on `origin/main` `511e1f8b4`: an edit to
`templates/agents/test-runner.md` was absent from the rebuilt `.claude/agents/test-runner.md`, and
the answer was still `ok`. The documented remedy for a stale install, asking the maker again,
cannot clear it until the edit is committed.

The committed `test-runner` agent card lacks the `testing_context.test_command` row its template
declares, so every build regenerates the card with one added line. This is recorded as occurrence 7
of KI-BP-015.
