---
title: "One shared check for answers to waiting runs"
date: "2026-12-24"
time: "13:30"
type: manual
components:
  - decision_kernel
summary: "Checking a person's answer to a waiting run and recording it exactly once now happens in one place, ready for the planning and build runs."
description: "New kernel/interaction/core.py (DK-900f-5, -i to -v). The decision kernel uses it already; its own person-channel rule stays off. Resuming a route run after a restart follows with DK-900b-1."
breaking: false
---

## Entry

An answer to a waiting run is checked and recorded in one shared place. If two answers arrive at the same time, one is recorded and the other is told what was recorded. A person's answer that did not come through a verified channel is refused for that reason, whatever it says about itself.

Decision runs use the shared check now and behave as before, with more detail in refusals: where the run waits, which answer was recorded, and which choices were offered. New answer records hold two more fields, the channel and who answered. Older records still load, but an older kernel install cannot read the new ones.

Continuing a planning or build run after a restart is not part of this change.
