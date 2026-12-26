---
title: "leafcutter wait and leafcutter result follow a run without polling it"
date: "2026-12-25"
time: "23:55"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "New commands leafcutter wait, which blocks until a run needs someone or stops, and leafcutter result, which shows its outcome and steps."
description: "DK-900e-3, DK-900e-3-i and DK-900e-5 without the usage figures (they wait for DK-900c). New read-only package kernel.graphs.following."
breaking: false
---

## Entry

`leafcutter wait <run-id>` blocks without calling a model and prints one object when the run waits for a person or a host node, completes, fails or is cancelled. A run already there is reported at once. The object names the run, its state, the pending question ids and, for a question to the person, where to answer; it holds nothing a session could answer with. A failed run whose step recorded a failure carries its code and whether it can be restarted; a failed decision run carries the reason `status` shows. A run answered but not continued is reported as `answered_not_continued`.

`leafcutter result <run-id>` prints the outcome, the steps in run order and the open failure. Per-step usage, the run total and the baseline comparison are not shown yet.

A run whose process was killed still says `running`, so a wait on it does not end by itself; stopping the wait changes nothing in the run.
