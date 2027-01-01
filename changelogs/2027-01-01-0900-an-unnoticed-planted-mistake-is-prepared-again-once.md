---
title: "A planted mistake that no test notices twice is prepared again once"
date: "2027-01-01"
time: "09:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Before a build run asks for new tests a further time, it has the preparer replace a planted mistake that went unnoticed twice."
description: "DK-900b-1-xvi. The one exception to: only the operator clears a stored wrong version (TQ-500g-1-xvi). The reset command takes --trigger build-run."
breaking: false
---

## Entry

A preparer could plant a mistake that no test can notice, for example one that looks for a text the checked program never prints. The build run then asked for new tests again and again.

At the second unnoticed check, before the test writer is asked again, the run now clears that one stored wrong version with the reset command, tells the preparer what it planted before and that the tests passed with it, and checks the new one. This happens at most once per wrong version in a run, only for a wrong version the run prepared itself, never for a declared or a noticed one. When the new one goes unnoticed too, the run goes on as before, and its question shows both alterations.

A run stopped before this change can be continued. It counts unnoticed checks only from then on.
