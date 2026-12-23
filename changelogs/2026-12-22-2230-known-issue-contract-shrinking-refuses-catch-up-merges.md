---
title: "Known issue filed: the contract-shrinking check refuses every catch-up merge after a branch removed tests"
date: "2026-12-22"
time: "22:30"
type: manual
components:
  - commit_guardian
summary: "New commit-guardian known issue KI-CG-20261222-contract-shrinking-merge-rejudges-branch-test-removals: during a merge of main, check-contract-shrinking judges the branch's own, already-committed test removals against MERGE_HEAD and pairs them with main's production changes, so the merge is refused and can only be committed with SKIP=check-contract-shrinking, which an agent cannot do."
description: "Documentation only: one new file under docs/known-issues/commit-guardian/ and its row plus the recounted totals (Open 90, Resolved 30) in docs/known-issues/commit-guardian.md. No code changes."
breaking: false
---

## Entry

PR #1560 removed 15 obsolete tests in a test-only commit that passed the contract-shrinking
check. Both later catch-up merges of `origin/main` were refused anyway: during a merge the check
judges the branch's earlier work against `MERGE_HEAD` and pairs it with main's production
changes from the full staged diff. Neither merge touched the test files. Both were committed by
a person with `SKIP=check-contract-shrinking`, because the shared commit step drops `SKIP` and
auto mode blocks the raw commit.

The new entry, graded medium, records the two code locations, the evidence from both merges,
and a fix direction: on the weakening side only, leave out paths whose staged content equals
`HEAD`, and keep the production side as the full staged diff.
