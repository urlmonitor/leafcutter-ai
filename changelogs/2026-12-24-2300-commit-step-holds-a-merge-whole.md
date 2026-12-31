---
title: "The commit step no longer loses main's files during a merge"
date: "2026-12-24"
time: "23:00"
type: manual
components:
  - build_orchestration
  - git_vcs_operations
summary: "While a merge, cherry-pick or revert is in progress, the shared commit step commits everything it brought in, or refuses and names the missing files."
description: "Builds BO-4500a-6 and BO-4500a-6-i to -v and closes KI-BO-20261222-commit-step-drops-main-on-a-partial-merge-commit."
breaking: false
---

## Entry

Committing a merge with only the resolved files named used to record a finished merge without the other files from main. Git then treated main as merged, so the loss stayed. The step now refuses such a call and lists the missing files. The same rule applies to a cherry-pick and a revert.

A file that is still in conflict blocks the commit, whether it was named or not. If the step cannot work out what the operation brought in, it refuses as well. After a refusal or a failed check the operation is still open.

Callers that commit during a merge must now name every file it brought in, including deleted files and both names of a renamed one. Every answer has three new keys: `operation`, `missing_paths` and `unresolved_paths`. Commits outside such an operation work as before.

Not covered: when none of the named files differs from the branch, for example after a merge resolved entirely to the branch's own version, the answer is still `nothing_to_commit` and the merge has to be concluded by hand. The reference page for the commit step lists the remaining limits.
