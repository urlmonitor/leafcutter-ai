---
title: "Catching up with main is one shared step that refuses instead of losing main's code (BO-4500d)"
date: "2026-12-21"
time: "19:00"
type: manual
components:
  - build_orchestration
summary: "New shared step sync_with_main.py brings a branch up to date with origin/main: it fetches first, makes a merge commit, audits the result against the fresh ref (and again after the workspace's commit checks), and refuses rather than silently dropping main's code. One JSON answer, deployed with its config."
description: "Fast-lane build of BO-4500d (branch fastlane/bo-4500d). Built acceptance criteria: BO-4500d and its 30 children. New templates/scripts/sync_with_main.py, sync_with_main_answer.py, sync_step_{config,git,audit,state,checks}.py, config/sync_step.json and its schema; new scripts/build_guard_source_paths.py (helpers moved out of build.py). Docs: docs/reference/sync-with-main-step.md, docs/how-to/catch-up-with-the-shared-line.md, docs/architecture/components/build-orchestration-catch-up-step.md."
breaking: false
---

## Entry

- New `sync_with_main.py`, the one step every route calls to catch a branch up with
  `origin/main`. It replaces the prose recipe in CLAUDE.md. It:
  - always fetches before it judges, so it never compares against a stale ref;
  - makes a merge commit only. It never squashes, rebases, fast-forwards, resets, stashes or
    pushes;
  - audits the result with the two-dot diff against the freshly fetched ref. A deletion of
    main's lines refuses the merge and names each file, unless the branch's own commits made
    it. That is decided by the exact lost line and its blame origin, never by equal text; an
    ambiguous loss counts as main's;
  - audits again when a commit check changed the index while recording the merge. If the
    recorded commit lost main's content, the answer is refused with
    `step_committed_tree_lost_shared_content`; the commit is kept and listed, never amended;
  - on a conflict, leaves the merge in progress and names the conflicted files; a second call
    finishes and audits the merge;
  - refuses on main or the default branch, on a dirty tree and when no checks are installed;
  - gives one JSON answer. An audit that inspected nothing is never reported as clean.
- Reason codes, policy and paths live in `config/sync_step.json`, checked against its schema;
  the build deploys both, and the closure guard knows the file.
- `build.py`'s eleven `_guard_source_paths_*` helpers moved unchanged to
  `scripts/build_guard_source_paths.py`.
- New reference page, how-to and architecture page for the step. Regression tests cover the
  merge-audit incidents in CLAUDE.md and KI-BO-20260909 against the step.
