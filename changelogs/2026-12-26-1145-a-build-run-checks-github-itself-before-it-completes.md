---
title: A build run checks GitHub itself before it counts its pull request as merged
date: "2026-12-26"
time: "11:45"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "A notification only wakes a waiting build run; the run then reads the pull request on GitHub without a model."
description: "DK-900b-1-i. New reading in kernel/graphs/pr_watch; no watcher and no merge question yet."
breaking: false
---

## Entry

A build run that waits for its pull request no longer takes a notification's word.

- Each notification wakes the run, which reads the pull request on GitHub with `gh`, using the account that
  `github_delivery` names. No model is called.
- The run completes only when GitHub says the pull request is merged, whatever its checks say. A claimed merge that
  GitHub does not confirm, or a GitHub that cannot be read, leaves the run waiting.
- A pull request closed without a merge still ends the run as failed.
- Runs that were already waiting before this change continue.

The same reading can also list the required checks of the target branch and their results. Nothing uses that yet: there is
no process that watches the pull request and no merge question.
