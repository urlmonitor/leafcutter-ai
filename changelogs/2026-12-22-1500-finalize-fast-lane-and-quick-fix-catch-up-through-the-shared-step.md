---
title: "finalize, the fast lane and quick-fix catch up through the shared step (BO-4500d-6)"
date: "2026-12-22"
time: "15:00"
type: manual
components:
  - build_orchestration
summary: "finalize-feature Step 2, the fast lane (after its commit, before its pull request) and quick-fix (before its push) now call sync_with_main.py and go on only when its answer reader says continue. Their own merge recipes are gone; a conflict halts, names the files and leaves the merge for a person."
description: "Build of BO-4500d-6 and its leaves -i (finalize-feature.js), -ii (fast-lane-ship.js) and -iii (quick-fix.js), started as a fast lane and finished by hand. sync_with_main_answer.py gains --reply-file. FIN-100b-1/-2/-3 are superseded by BO-4500d-6-i. fast-lane-ship.js grows from 1311 to 1336 measured lines under a user-approved file-size exception. Also files KI-BO-20261222-commit-step-drops-main-on-a-partial-merge-commit and KI-ACD-20261222-resume-takes-merged-stage-commits-as-its-own."
breaking: false
---

## Entry

- The three routes that push a branch now catch up with `origin/main` through the shared step
  `sync_with_main.py` and act only on its answer reader's decision:
  - **finalize-feature Step 2** replaces its own fetch, ancestry check, `--no-commit --no-ff`
    merge and `merge --abort` with the step. A refusal, an unrecognised answer, lost shared
    lines, a failing check or a conflict halts Step 2 with the reader's reason. A conflict
    names the files and the workspace and leaves the merge in progress, with the arguments to
    re-run finalize on that same workspace.
  - **The fast lane** catches up after its commit and before its pull request. A halt reports
    `failing_phase: "catch-up"`, the worktree and any conflicted files, and opens no pull
    request.
  - **quick-fix** catches up after its changelog commit and before its push, and stops with
    the reader's reason instead of pushing.
- Each route makes two single-command calls: the step writes its reply to a file under the
  workspace's `.git/`, and the reader reads it with the new `--reply-file` option (stdin stays
  the default). The reader deletes the file once read, so a stale reply is never read twice.
- A dirty tree or a workspace with no commit checks now stops the fast lane and quick-fix where
  they used to push.
- FIN-100b-1, -2 and -3 (the old Step 2 recipe) are superseded by BO-4500d-6-i, and their
  JS-text tests are replaced by behavioural tests against real repositories with a local origin.
- `fast-lane-ship.js` grew by 25 measured lines (1311 to 1336, limit 1000) under a recorded
  file-size exception the user approved; `finalize-feature.js` shrank from 1298 to 1262.
- New known issues: KI-BO-20261222-commit-step-drops-main-on-a-partial-merge-commit and
  KI-ACD-20261222-resume-takes-merged-stage-commits-as-its-own.
