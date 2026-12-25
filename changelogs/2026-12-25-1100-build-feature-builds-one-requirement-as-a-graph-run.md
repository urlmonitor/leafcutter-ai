---
title: "leafcutter run build-feature builds one approved requirement"
date: "2026-12-25"
time: "11:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "leafcutter run build-feature <AC-id> builds one approved requirement as a graph run: code steps decide and check, only the four authoring steps call a model."
description: "DK-900b-1, DK-900b-1-ii. New package kernel.graphs.build_run, carried by GRAPH_RUN_FILES with the build path rules of the standalone specialists."
breaking: false
---

## Entry

The run claims the requirement, has the tests written, proves them red, has the change written, proves it green, has it reviewed, writes the changelog entry, runs the named wrong versions, marks the requirement done, commits exactly the files it wrote, catches up with the default branch, pushes, opens the pull request and waits until it is merged. It never merges.

It refuses before the first model call: any uncommitted or untracked file, commits origin/main does not have, a default or detached branch, a requirement that is not approved, is finished, claimed or blocked, uncommitted relevant files, a requirement whose children are not all proven, and a role that cannot run on its own. A change in the workspace that the run did not make stops it; nothing of it is committed or removed. A failed run that cannot be continued releases its claim. A failed red gate redrafts the tests once and then asks: retry, redraft or cancel. A failed green gate, or a wrong version no test catches, does the same with the coder.

It pushes exactly its own commit: the shared review step has a new `--expect-head` option and refuses with `policy_head_moved` when the head is another commit. The notification that the pull request is merged or closed must name its number (`pr_number`); a closed, unmerged pull request ends the run as failed.

Limits: one requirement per run, on a clean workspace. A stopped run can be continued by `continue_build_run`; there is no command for it yet, and `leafcutter answer` refuses build runs until the answer entry ships.
