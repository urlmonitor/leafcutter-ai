---
title: "Requirements: a build run asks before it merges, and notices finished checks by itself"
date: "2026-12-26"
time: "00:40"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "Ten requirements approved for the merge question of a build run and for the process that watches its pull request."
description: "BO-4600i-1 with i-1-i to i-1-vii, DK-900e-1-iii and DK-900e-1-iv. Requirements only; no behaviour changes yet."
breaking: false
---

## Entry

The requirements for the last step of a build run are approved.

- Once the required checks have finished, the run asks the person whether to merge, to request changes or to leave the
  pull request open. Only the person's own answer can merge, and nothing is merged while a required check is red.
- A small background process without a model watches the pull request and wakes the run. After an interruption, such as a
  restart of the computer, the next look at the run list starts it again.

These are requirements only. The behaviour follows with the code.
