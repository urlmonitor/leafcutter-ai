---
title: "The shared commit step commits a deletion staged with git rm"
date: "2026-12-14"
time: "12:00"
type: manual
components:
  - build_orchestration
  - git_vcs_operations
summary: "The shared commit step decided whether a named path exists from git ls-files (the index) alone. A file removed with git rm is no longer in the index, so the step refused it as policy_path_not_found and a deletion could not be committed through it. The set of known paths is now the index plus the HEAD tree; unstaged deletions and paths git never knew behave as before."
description: "templates/scripts/commit_changes.py (_known_paths: index plus HEAD tree); test unit_tests/build_orchestration/test_commit_step_staged_deletion.py (two git rm cases, three unchanged-behaviour guards)."
commits:
breaking: false
---

## Entry

Naming a file you removed with `git rm` in the commit list no longer stops the commit with
`policy_path_not_found`. The commit step now counts a path as known when it is in the index or
in the last commit, so a staged deletion is committed like any other change. Paths git never
knew about are still refused.
