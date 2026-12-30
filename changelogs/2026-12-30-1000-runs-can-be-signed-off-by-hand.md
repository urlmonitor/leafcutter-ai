---
title: "A run can be signed off by hand"
date: "2026-12-30"
time: "10:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
  - atlas_frontend
summary: "A run whose work a person finished by hand can be marked so; it then stands with the finished runs, labelled Signed off by hand."
description: "A manual_done.json in the run's folder marks the run (BO-4600f-5). Its recorded state stays; no run file is changed."
breaking: false
---

## Entry

Runs whose work was finished by hand used to stand as waiting or failed for good.

- Put `manual_done.json` into the run's folder, with `run_id`, `marked_at` and `reason`, and optionally `requirement`, `pull_request` and `commit`.
- The run list gives such a run among the finished ones. It has no place and waits for nobody; its recorded state stays.
- The run is closed for every caller: it is not watched or woken, `answer` does not list it, an answer or `resume` is refused, and `wait` and `result` report it as signed off. `cancel` works as before. To open it again, remove the file. One exception: `python -m kernel resume` can still continue a decision run.
- Atlas shows "Signed off by hand" in place of the state, without the old failure reason; the run page shows the reason, the proof, the recorded state and that history.
- A file that cannot be read, names another run or lacks a time or reason is ignored, as is a file beside a completed or cancelled run. While a run is running, being woken or started, the file has no effect; it counts once the run has stopped.
