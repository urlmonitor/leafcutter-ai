---
title: "The contract-shrinking check reads non-ASCII diffs and says so when it cannot read one"
date: "2026-12-24"
time: "18:50"
type: manual
components:
  - commit_guardian
  - git_vcs_operations
summary: "The contract-shrinking check no longer crashes on non-ASCII diffs, and an unreadable diff is reported as could-not-check while the commit goes ahead."
description: "Fast-lane build of GE-120e-1-iv and GE-120e-1-v."
breaking: false
---

## Entry

- The contract-shrinking check reads git output as UTF-8 on every platform, for ordinary commits and merges. A byte that is not valid UTF-8 is replaced, and the rest of the diff is still checked.
- When git cannot deliver the diff, the check prints one message naming the git command and the cause, reports `could_not_check`, and lets the commit go ahead. Before, a failed read of the full staged diff blocked the commit.
- The shared change-set source now also treats a git error, or missing output, from a diff read as could-not-check instead of as an empty diff. Every check that uses it sees this.
- Limit: if the check is installed without `_operation_record.py`, it reports `could_not_check` on every commit. A normal build always installs both files.
