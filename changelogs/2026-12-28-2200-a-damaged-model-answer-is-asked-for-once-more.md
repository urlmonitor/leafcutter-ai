---
title: "A damaged model answer is asked for once more before the run stops"
date: "2026-12-28"
time: "22:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A build or planning run now repeats a model step once when its answer is damaged or cut-off JSON, instead of stopping at once."
description: "The repeated step is told what was wrong and where, and runs with the same assignment, model and allowance. Both calls are recorded with their own usage. No third call is made and nothing is repaired."
breaking: false
---

## Entry

A slip in a long JSON answer used to stop a build or planning run until a person continued it.

- The step is now asked once more by itself and is told what was wrong and where. The damaged answer is not sent back and not repaired.
- If the second answer passes, the run goes on with it. Both calls are recorded with their own usage, so the extra cost is visible.
- If the second answer is damaged too, the step stops as before and can be continued.
- An answer that holds no JSON object, or is refused for any other reason, is not asked for again. Nor is there a second call when the run has been cancelled or the longer context is over the step's allowance.
