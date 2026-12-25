---
title: "A model step over its allowance stops before the model is called"
date: "2026-12-25"
time: "23:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "The token allowance of a model step is now checked against everything that would be sent, so a step that is too large costs nothing."
description: "Fixes DK-900b-2 and DK-900b-2-i. The allowance check counted only the context the run assembled, not the role instructions or the evidence the specialist gathers itself. Also runs the specialist detached from a calling graph, so a step run again is not answered from the caller's checkpoint."
breaking: false
---

## Entry

The size measured before a model call is now the protocol frame, the installed role instructions and the evidence together, for every planning and build role. A step over its allowance stops restartably with `context_allowance_exceeded` and leaves no usage record. Before, two real planning calls started at 102,540 and 134,222 tokens against an allowance of 40,000 and only logged a warning.

For `claude` the count is now bytes divided by two plus 3,000, so that it does not undercount those two calls. The 3,000 is an assumption for what the CLI adds.

Roles are sent less: the product-owner gets the fields it reads of each record and the criteria of goals only, the mock-data-author gets the dataset to grow in full and the others by name, the flow-author gets records only for the entities it wires, and a new file under review is sent once, in the diff. What is left out is named.

A review over its allowance gets the largest modified files as diff only and names them; the diff is never cut. A text file marked `-diff` or `binary` in `.gitattributes` now reaches the reviewer.

Steps now have their own allowance where needed, at most 120,000; the default stays 40,000. A review whose diff alone is too large, and unusually large targets or datasets, are still refused.

A route graph with a checkpointer that ran a failed step again got the earlier answer back without a model call. It now calls the model again.

A standalone run without an allowance counts nothing.
