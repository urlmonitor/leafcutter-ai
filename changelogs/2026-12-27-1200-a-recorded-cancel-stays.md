---
title: "A cancel and a continue of one run no longer both succeed"
date: "2026-12-27"
time: "12:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A cancel recorded on a planning or build run stays: a continue at the same moment is refused, and a late report from the run's process changes nothing."
description: "DK-900f-2-iii. The run store refuses every write that would change the status or the recorded cancel of a cancelled run."
breaking: false
---

## Entry

Before, a `cancel` that arrived while a waiting run was being continued could be overwritten with `running`, and the run went on. Now exactly one of the two is accepted. When the cancel comes first, the continue is refused because the run is cancelled, and no step or model call follows. When the continue comes first, the cancel is refused as `run_not_cancellable` and names the status the run had then.

A process of the run that reports after the cancel changes nothing: the run stays `cancelled` with who cancelled it, the channel and the time. A build run whose process is working ends as cancelled and releases its claim; a `cancel` at the terminal of a waiting build run still leaves the requirement at `in_progress`. An error in a step of a cancelled run is still written to the run's log with its traceback.
