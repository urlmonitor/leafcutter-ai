---
title: "KI-BO-20261222-commit-step-asks-the-commit-agent-to-stage-everything — the fast lane's commit phase tells the commit agent to \"stage every change in the worktree (add all)\" and names no files, which the commit agent's own charter refuses, so a run can halt at commit with all work done"
description: "medium — fast-lane-ship.js:1786-1787 instructs 'Stage every change in the worktree at <path> (add all)' and passes no file list; templates/agents/commit.md takes only an explicit file list (:45, :177, :504) and, with nothing staged and no list, commits nothing (:184-191). In wf_f8e1f7e7-a8c (TQ-700c-2, 2026-12-22) the commit agent refused on exactly that ground after mark_done had set TQ-700c-2 done; the lane rolled it back to todo and opened no PR. In 4 other TQ-700 runs the same agent did stage and reached the hooks."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-029.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261222-a-halt-releases-the-whole-build-set.md
---

# KI-BO-20261222-commit-step-asks-the-commit-agent-to-stage-everything — the lane's commit instruction contradicts the commit agent's charter

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. When it fires, the run halts at its last step with every gate passed, and
  the claims are rolled back. It fired on 1 of the 5 TQ-700 runs that reached the commit phase;
  the other 4 staged and then met the density hook
  (`KI-BO-20261222-fast-lane-tests-land-in-a-folder-at-the-density-cap`). The conflict is in the
  code on every run; which side the agent takes is its own judgement.
- **Status:** open, no AC.
- **Occurrences:** 1. `wf_f8e1f7e7-a8c` (`TQ-700c-2`, branch `ac/tq-700-run-tests`, 2026-12-22);
  committed by hand in `112b7ba46`.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`):
  - `templates/workflows-js/fast-lane-ship.js:1786-1787` — Step 2 of the commit prompt:
    "Stage everything on the worktree: ... Stage every change in the worktree at
    `${worktreePath}` (add all)." Only the knowledge-routing files are named (`:1721-1724`).
  - `templates/workflows-js/fast-lane-ship.js:1602-1606` — the comment that says the changelog
    entry relies on "the Commit phase's own `git add -A`".
  - `templates/agents/commit.md:45` (input: "Explicit list of repo files to commit (never a
    directory, glob or "all")"), `:177-181` (never accept an "all" request, never sweep the work
    tree), `:184-192` (a supervised dispatch with no list commits what is staged plus the files the
    dispatch names; "If nothing is staged and the dispatch names no file, return `blocker`"),
    `:504` ("commit everything" / a directory / a glob → refuse).
  - `:1826-1832` — a failed commit rolls every claim back to `todo`, including ACs `mark_done` has
    just set `done`.

## Symptom

The commit phase returns `status: error`: "No commit was made. Step 1 succeeded: mark_done returned
{"marked_done": ["TQ-700c-2"], "all_done": true, "stale": []} ... Step 2 asks me to stage everything,
and I can't do that. The commit step only takes an explicit file list, never an "add all" sweep, and
nothing was pre-staged ... The dispatch also names no files, so I can't build a list without
guessing." It then lists the 3 modified and 4 untracked files. `release-on-commit-fail` returned
`{"released": ["TQ-700c-2"]}`.

## Mechanism

When `KI-BO-029` was filed (2026-08-18) the lane's commit phase staged with `git add -A`; that entry
records the sweep's other consequence (unrelated generated files in every fast-lane PR). The commit
agent now runs the shared commit step with an explicit file list, refuses "all" (`commit.md:177-181`)
and, given no list and nothing staged, must return a blocker (`:191-192`). The lane's prompt still
says "add all", so it asks the agent for something its charter forbids and gives it no list to use
instead. The lane knows the list: the coder's `files_modified`, the test writer's tests, the
changelog entry path, the built AC records and the knowledge-routing manifest.

## Detection

A halt at `failing_phase: commit` whose detail says the agent will not "stage everything" / "add
all", with `git diff --cached` empty.

## Workaround

Commit by hand with the files the agent listed (after checking them), and set the built ACs back to
`done` (the lane rolled them to `todo`).

## Fix direction (not decided)

Compute the file set in the workflow (coder `files_modified` ∪ test files written ∪ changelog
`entry_path` ∪ the built AC record paths ∪ the knowledge manifest), make every path repo-relative,
and pass it to the commit agent as its explicit list. That also closes `KI-BO-029` fix (a). Size
ratchet: see `KI-BO-20260930-fast-lane-ship-is-649-lines-over-and-cannot-grow`.

**Pattern:** a caller's prompt that outlived a change to the callee's contract; the callee follows
its contract, and the caller halts.
