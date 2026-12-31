---
title: "leafcutter run starts a route in its own process"
date: "2026-12-25"
time: "10:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "leafcutter run <route> writes the run record, starts the run in a detached process and answers at once with the run id."
description: "DK-900e-1, DK-900e-1-i, DK-900e-1-ii. New kernel.graphs.routes (route registry) and kernel.graphs.worker (start and run process). RunRecord gains route, subject_ids, started_at and started_via, left out when unset."
breaking: false
---

## Entry

`leafcutter run <route> [<subject-id>...] [--request FILE] [--workspace DIR]` starts a run and returns `{run_id, status, route, run_dir}` without waiting for any step, whether an agent session, Atlas or a terminal calls it. The run lives in its own process; its output is in `worker.log` in the run's folder. An unknown route is refused with the registered names and nothing is created. `leafcutter agent run` is unchanged.

`plan-feature` and `build-feature` are registered, but neither graph ships yet: starting one answers `route_unavailable` and writes nothing.

Limits: the recorded starting channel (session, atlas or terminal) is what the caller's environment and arguments said; it proves nothing about who called. A run whose process was killed keeps saying `running`; detecting that is DK-900f-2.

An install that lists runs has to be updated before runs started this way are read by it: an older reader refuses a `run.json` with the new fields.
