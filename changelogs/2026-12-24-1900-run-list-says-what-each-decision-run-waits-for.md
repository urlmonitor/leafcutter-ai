---
title: "The run list says what each decision run is about and what it waits for"
date: "2026-12-24"
time: "19:00"
type: manual
components:
  - decision_kernel
summary: "leafcutter list and status give each decision run a name, whom and what it waits for, its times and its history; a run with a broken record is listed as unreadable."
description: "DK-900e-2-iv and DK-900e-2-ii. The kernel records name, run_kind and end_reason in run.json. Earlier run.json files still load."
breaking: false
---

## Entry

A decision run now shows its name, whether it waits for the person or the agent session and for what, when it started and last changed, and why it failed. Its status gives a history of what was asked, received and answered.

A run whose record cannot be read is listed with the marker `unreadable` and the name of the file, instead of being left out.

An install that lists runs has to be updated before a kernel checkout that writes them: an older reader refuses a `run.json` with the new fields.
