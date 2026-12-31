---
title: "A build run does not start when a folder would hold more files than the commit allows"
date: "2026-12-31"
time: "03:55"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A build run whose new files would overfill a folder is now refused at the start, before any model is paid for, and the refusal says which folder is full."
description: "Built acceptance criterion: DK-900b-1-x. The start check runs the commit's own folder check on a private git index of HEAD plus the files the build will add. Files modified: kernel/graphs/build_run/preflight.py, kernel/graphs/build_run/scripts.py, kernel/graphs/build_run/tree.py; new test: tests/kernel/integration/build_run/producers/test_dk_900b_1_x_folder_limit.py."
breaking: false
---

## Entry

A build run could work for a long time and then fail at its commit, because its new file was one too many for a folder. The start now asks the commit's own folder check about the files the build will add, with that check's counting, exceptions and limit. If a folder would be too full, the run does not start: the message names the folder, how many files it would hold and the limit, and asks for another folder in the test design or the declared files. Folders that were already too full do not stop a start. An install without the folder check, or a check that gives no answer, starts no build run.
