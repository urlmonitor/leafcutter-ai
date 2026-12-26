---
title: "An answered build run goes on by itself"
date: "2026-12-25"
time: "23:50"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A person answers a gate of a build-feature run with leafcutter answer, and the same run continues."
description: "DK-900b-1-ii, DK-900f-1, DK-900f-5. New kernel.graphs.build_run.answer (check, resume); the route is restartable_answer; continue_build_run applies a recorded gate answer."
breaking: false
---

## Entry

`leafcutter answer` and `leafcutter submit` now take the answer of a `build-feature` gate (red gate, green gate, wrong-version check): `retry`, `redraft` or `cancel`. The same run continues in its own process. No finished commit, push, pull request, changelog entry or model call is repeated.

An answer the run or its workspace cannot take is refused before it is recorded. A continuation that fails leaves the run restartable. `continue_build_run` applies a recorded answer, finishes a question the process died while asking, settles a run whose graph had already ended, and refuses a cancelled run. There is no command for it yet.

The gate's `cancel` removes the run's own files and releases the claim. A file somebody changed since the run wrote it stays as it is; in the requirement record only the claim line is set back to `todo`. The run record names what was left or removed, and says so where the claim is still held (also in the git index).
