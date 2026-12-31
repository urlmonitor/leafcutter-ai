---
title: "Standalone agent time limit no longer pays for the lint loop's checks"
date: "2026-12-24"
time: "17:00"
type: manual
components:
  - decision_kernel
summary: "The generic graph leaves the time spent in pre-node and post-validator hooks out of the specialist's limits.seconds, so the BA lint loop's snapshot clone and lint run can no longer get a correct draft rejected as over time (DK-700f-4-vii)."
description: "graph/factory.py run() measures the wall-clock time of the pre-node and post-validator hook phases and moves the admitted run's start later by that time before validation. A provider call that by itself exceeds the limit is still rejected. Resolves KI-DK-20261223-time-limit-counts-snapshot-and-lint."
breaking: false
---

## Entry

A specialist run inside the BA lint loop is no longer charged for the loop's own checks. Before, the time limit an assignment sets for the specialist started at admission, and the loop's snapshot clone and lint run were counted against it, so a correct draft could be rejected as "Assignment time limit exceeded". The graph now leaves the time its pre-node and post-validator hooks take out of the limit. A provider call that is itself too slow is still rejected. The known issue is moved to resolved.
