---
title: "A run whose process died says so, and `leafcutter resume` continues it"
date: "2026-12-26"
time: "14:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "status, list and wait mark a planning or build run whose process is gone. leafcutter resume <run-id> continues it from its last saved step."
description: "DK-900f-2, DK-900f-2-i. Liveness is decided by locks in the run's folder. A run started before this change and stopped after its first saved step is refused."
breaking: false
---

## Entry

A planning or build run whose process was killed still says `running`, but `status`, `list` and `wait` now add `process_alive: false`, and a `wait` on it ends.

`leafcutter resume <run-id>` continues it under the same id from its last saved step. A finished step is not run or paid again. A build step whose result was saved just before the process died keeps its drafted files. The command also continues a failed run that is restartable, which `status` already named.

It refuses a run that is still running, and a waiting, completed, cancelled or finally failed one. It also refuses when the route changed since the run started, or the workspace is gone or on another branch. A run started before this change records no route, so after its first saved step it is refused too.

`run`, `answer` and `resume` now answer only once the new process has taken the run. The new process holds the run from its creation, so a starting run is neither shown as dead nor started twice, also when the command is killed meanwhile.

A build run killed between its commit and the record of that step continues with the same commit. `cancel` or a second answer while an answered run is being started is refused as `run_still_running`.
