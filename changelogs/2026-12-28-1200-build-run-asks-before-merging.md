---
title: "A build run asks you whether to merge its pull request"
date: "2026-12-28"
time: "12:00"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "Once the required checks of its pull request have finished, a build run asks \"Merge pull request N?\" and merges, or leaves it open, only on your answer."
description: "A new merge question with the answers merge, request changes (not yet possible) and leave open, and one shared merge step (scripts/merge_pr.py) with its method in config/merge_pr_step.json."
breaking: false
---

## Entry

A build run no longer just waits for someone to merge its pull request. When the required checks have finished, green or red, it reads waiting for a person and asks whether to merge, naming the branch, the address, the commit and the state of the checks. The question is in the list of open questions.

Nothing is merged without an answer a person gave through a verified channel. Right before merging, the pull request is read again: with a new commit, a required check that has not passed or cannot be read, or a conflict, nothing is merged and the run asks again, saying why. The merge is bound to the commit you were shown.

The question also names the target branch. If the target changes before the merge, nothing is merged and you are asked again. A target branch with a merge queue is never queued or auto-merged by a run; merge that pull request on GitHub. If a merge was started and GitHub did not confirm it, the question says the outcome is unknown, and leave open reads GitHub before the run ends. While checks run again, for example after a push, the run waits and asks when they have finished.

The merge method is `merge`; `config/merge_pr_step.json` also allows `squash` and `rebase`. `request changes` is offered but refused in this version.
