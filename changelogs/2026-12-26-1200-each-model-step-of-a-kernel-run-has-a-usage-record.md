---
title: Each model step of a kernel run has a usage record
date: "2026-12-26"
time: "12:00"
type: manual
components: 
  - decision_kernel
summary: A run now keeps, for each model step, what it used and who served it, and can give a per-step breakdown.
description: "Unknown figures stay unknown instead of showing as 0, and offline practice runs are kept out of live figures. Atlas and `leafcutter result` do not show the breakdown yet, and there is no comparison against a baseline."
breaking: false
---

## Entry

Each model step of a build or planning run now records which role ran it, who served the model and whether the call was live or offline practice, next to the token counts it already kept. From these records a run can give a breakdown of every step, whose total is the sum of its live records.

A call to the model is recorded before it is launched, and the result then takes the place of that entry. If the worker stops during the call, or its result cannot be stored, the step therefore stays in the breakdown with unknown usage. Running the step again adds a second record. Such an entry is not treated as a finished step and does not appear in the step list. A call that never started is not counted.

Unknown figures stay unknown. A live reply that leaves out some or all counts, cache counts included, lets the step go on; the missing figures are named, the known ones stay in the total, and the total is marked incomplete and names the step. A run whose only calls reported nothing shows unknown, not 0, in the summary of live runs.

An answer that was refused keeps what it reported: over the token budget, without text, after too many turns, over the output token limit, or rejected by the step's checks. A call that failed for any other reason, for example a server error while the answer was being sent, keeps the input counts it reported, but its output is recorded as unknown, because the reported figure may only be what had arrived. A call that reported nothing, for example one that hit a time limit, is recorded as unknown with the reason.

A reply can come from more than one model. The counts then cover all of them, the record names the model that did the step's work, and the others are listed with their own counts.

A direct `leafcutter agent run` still reports the provider as unavailable for missing or partial usage.

This is the library behind a later usage display. No command or screen shows the breakdown yet, and there is no comparison against a baseline.
