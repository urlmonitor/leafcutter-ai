---
title: "A build run closes finished parents in its own commit"
date: "2026-12-28"
time: "18:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A kernel build run now closes each finished parent of the requirement it marks done, and updates the product-truth statuses, in the same commit."
description: "The done mark ran on a copy of the requirement outside git, so the parent roll-up always failed and no flow status followed."
breaking: false
---

## Entry

A kernel build run marked its requirement done, but never closed a parent: only `parents.error` was set in the step's result.

- The done mark now runs on a copy of the workspace in the run's folder. Parents whose children are all proven close in the run's commit.
- Where the project has `docs/product-truth/scripts/generate_product_truth.py`, its flow and index statuses follow in the same commit. If the generator already fails before the done mark, no derived file is updated and the step's result says so in `product_truth_error`.
- A final failure or a cancel before the commit also takes back the flow and index files.
- The done mark tried at the start of a run could write a file into a repository around the run folder; it no longer can.
- What the done mark could not do (parents not closed, product truth not updated) is said in the run's status, in a failure's remedy and in the pull request.
- After a final failure the message names what was taken back and what a person's change kept, and a parent that still reads done.
