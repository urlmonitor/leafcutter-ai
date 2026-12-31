---
title: A build run names the existing tests its change breaks
date: "2026-12-31"
time: "12:00"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: After its green gate a build run runs the existing tests that use the changed code and names the broken ones in its pull request.
description: DK-900b-1-xii. New package kernel/graphs/build_run/existing_test_runs. Finished by hand after build run gr-build-38835094.
breaking: false
---

## Entry

After its green gate passes, a build run now also runs the existing tests that use the changed code, and its pull request names the ones that broke, each with its error. It also says how many had failed before and which files were not run or cannot run on this machine.

This only reports. The run goes on whatever the tests show, or when they cannot be run, and calls no further model. A test counts as using a changed file when it imports it itself, through test helpers or through at most two other files of the product. The same draft is not tested twice, and after half an hour of testing in one run a further draft is not tested.
