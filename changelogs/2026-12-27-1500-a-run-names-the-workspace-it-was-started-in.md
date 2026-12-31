---
title: "A run names the workspace it was started in, and Atlas names the failed step as the step list does"
date: "2026-12-27"
time: "15:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
  - atlas_frontend
summary: "A planning or build run records the workspace it was started in, so the run list, the status and Atlas name it. On a failed run, Atlas names the step that the step list marks failed."
description: "BO-4600f-3, BO-4600g-3-ii."
breaking: false
---

## Entry

A planning or build run now asks the workspace maker which workspace it was started in and records the answer. `leafcutter list`, `leafcutter status` and Atlas then name the workspace with its kind, folder and state, also after it has been cleared. Before, they said the run works without one.

The branch of the run stays the one its folder was on at the start. The workspace entry gives the branch the workspace was made for, which can be an older one.

A partly made or half-cleared workspace is recorded too, and reads as being created or cleared. A run started in a subfolder of a workspace records that workspace.

Nothing is recorded for a folder the maker does not know, or when the maker does not answer within 60 seconds. The run starts anyway, and the reason is written to the run's `worker.log`. Runs stored before this change are not rewritten.

Once a run has a recorded workspace, `leafcutter list` and `status` ask the maker for its state. The maker's `list` command now reads each workspace's HEAD from its files and starts git only where that does not settle it, so it answers in a fraction of the time. A workspace record that cannot be read, or a damaged repository whose git messages are not UTF-8, no longer makes the whole `list` fail. If the maker has not answered within 15 seconds, the state is shown as unknown with the reason, and everything else is given as usual.

In Atlas, the failure block of a run whose recorded node is an internal name now shows the label of the one step the step list marks failed.
