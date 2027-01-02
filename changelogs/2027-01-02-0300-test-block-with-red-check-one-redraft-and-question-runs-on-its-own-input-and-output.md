---
title: "Test block with red check, one redraft and question runs on its own input and output"
date: "2027-01-02"
time: "03:00"
type: manual
components: 
  - decision_kernel
summary: "Fast-lane delivery of 'Test block with red check, one redraft and question runs on its own input and output'."
description: "Fast-lane build of DK-1300a-1 (branch fastlane/test-block-1), completed by hand. Built acceptance criteria: DK-1300a-1. New: kernel/graphs/test_block (the block) and kernel/graphs/workspace_steps (what the block and the build run share; tree.py and models.py moved there from kernel/graphs/build_run). Changed: the build run imports these steps, scripts/build_phases_graph_runs.py, config/package_boundary.json."
breaking: false
---

## Entry

- The test writer, the red check, the one redraft without asking and the question to a person are now a graph
  of their own, `kernel/graphs/test_block/graph.py`. Any flow can hold it: `build(env).compile()` is a node.
- The block has a written input and output (`BlockInput` and `BlockOutput` in `state.py`) and reads nothing else of
  the flow around it. The input carries what a return of the tests needs: the answer of the check, open review
  findings, the earlier tests, the counts of the run and a kept draft of the coder.
- There is one implementation of each step. The build run runs the block's functions; its order, edges, records
  and questions are unchanged, so a run started before can still be continued.
- An answer the question does not offer no longer counts as a cancel in the block: it waits on.
- An answer names its question. A process that ended while the block asked again would otherwise have used the old
  answer for the new question.
