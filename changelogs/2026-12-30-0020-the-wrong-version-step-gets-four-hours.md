---
title: "The wrong-version step of a build run gets four hours"
date: "2026-12-30"
time: "00:20"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A build run no longer stops at the final check only because there are many wrong versions."
description: "The build run gives the wrong-version step an overall limit of 14400 seconds and waits 14700 seconds for its answer (DK-900b-1-vi)."
breaking: false
---

## Entry

Until now a build run with many wrong versions to run could stop at the final check after one hour, although none of them was hanging.

- The wrong-version step now has four hours overall, and the run waits a little longer than that for its answer.
- A single hanging version is still ended by its own limit and named.
- Every other script the build run calls keeps its limit of 3900 seconds.
