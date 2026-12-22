---
title: "Requirements: catching up with main is one shared step that refuses instead of losing main's code (BO-4500d)"
date: "2026-12-21"
time: "12:04"
type: manual
components:
  - build_orchestration
summary: "New approved requirement tree BO-4500d (31 records) for one shared step, sync_with_main.py, that every route calls to bring a branch up to date with origin/main. It turns the CLAUDE.md catch-up recipe into a step that fetches first, makes a merge commit, audits the result against the fresh ref and refuses rather than silently dropping main's code. Requirements only; no code."
description: "New BO-4500d L1 with five L2s and 25 L3s under docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/. BO-4500.yaml covered_by gains BO-4500d."
commits:
breaking: false
---

## Entry

Catching a branch up with `origin/main` is today a prose recipe in CLAUDE.md, plus
differing copies in finalize-feature.js and the pull-request agent. Catch-up merges have
already dropped main's code with every test still green (the incidents in CLAUDE.md and
KI-BO-20260909). BO-4500d specifies the one shared step, `sync_with_main.py`, that replaces them.
Every route calls it, first as a node in the LangGraph routes (ADR-084, ADR-086 §4).

The step:

- always fetches before it judges, so it never compares against a stale ref;
- makes a merge commit only. It never squashes, rebases, fast-forwards or pushes;
- audits the result with the two-dot diff against the freshly fetched ref. A deletion of
  main's lines stops the step and names each file and line count, unless the branch's own
  commits made it, matched line by line and fail-closed;
- on a conflict, leaves the merge in progress and names the conflicted files. Resolving them
  is a separate agent node, and a second call finishes and audits the merge;
- refuses on main or the default branch, refuses a dirty tree (never stashes it) and refuses
  when no checks are installed;
- gives one JSON answer. An audit that inspected nothing is never reported as clean.

The regression tests for the incidents in the CLAUDE.md section "Post-origin/main-merge diff
audit" and for KI-BO-20260909 are specified to run against the step. Its consumers are
recorded for ADR-064. All 31 records are approved at priority high after an independent
review.
