---
title: A build run that waits for its pull request wakes up by itself
date: "2026-12-26"
time: "18:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A small background watcher wakes a waiting build run once its checks have finished."
description: "DK-900e-1-iii and DK-900e-1-iv. New watcher in kernel/graphs/pr_watch; list and status show it and start it again."
breaking: false
---

## Entry

When a build run starts to wait for its pull request, one small background process watches that pull request.

- It looks at GitHub every 60 seconds (`github_delivery.checks_interval_seconds`, at least 10), calls no model
  and only reads. It wakes the run once when every required check of the newest commit has finished, or when the
  pull request is merged or closed.
- `leafcutter list` and `status` show the watching of a waiting run (`watch`). If it was interrupted, for
  example by a restart of the computer, they say so and start it again.
- One `list` starts at most 5 watchers again; the next one takes the next 5. A watcher that cannot wake its
  run (no LangGraph, install removed) ends, so one from a working install takes over.
- While GitHub cannot be read, the run keeps waiting and its status says since when and why.
- A passing problem at the wake-up (a rebuild in progress, a full disk, a busy database) does not fail the run:
  it keeps waiting, `watch.wake_failed` says since when and why, and the next look tries again.
- While the watcher drives the woken run, the run reads as alive and `resume` refuses it. If the watcher is killed,
  the run reads as stopped, `leafcutter resume` continues it, and the watching starts again when it waits.
