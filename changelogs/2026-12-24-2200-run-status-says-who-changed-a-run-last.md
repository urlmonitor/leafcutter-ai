---
title: "A run's status says who or what changed it last, when and why"
date: "2026-12-24"
time: "22:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "leafcutter status gives last_status_change: by person or runner, channel, time and reason."
description: "BO-4600g-2. Decision runs write last_status_change into run.json in the same update as the state. Earlier run.json files still load and read null."
breaking: false
---

## Entry

The status of a run now says how it ended or since when it waits: who changed its state last (the person or the runner), through which channel, when and why. Reading a run is never counted as a change. A run recorded before this reads `null`.

An install that lists runs has to be updated before a kernel checkout that writes them: an older reader refuses a `run.json` with the new field.
