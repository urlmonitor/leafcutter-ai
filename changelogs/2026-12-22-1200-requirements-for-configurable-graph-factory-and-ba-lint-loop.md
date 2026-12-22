---
title: Requirements for the configurable graph factory and the BA lint loop
date: "2026-12-22"
time: "12:00"
type: manual
components: 
  - decision_kernel
summary: "Approved requirements (priority high) for one configurable graph factory shared by all specialists and the bounded BA draft-lint-correct loop as its first configured use, with product-truth flow and pinned mock data."
description: "Adds DK-700f-4 (generic configurable graph factory around the shared runner, trusted hook registry, build-compiled hook catalog) and DK-700f-5 (BA draft, lint, one correction, publish only a validated batch) with their children, plus DK-700d-3-ii (recorded Claude-host substitute proves the installed BA prompt reaches the host). Adds the ba-lint-correction flow, the ba-lint-subgraph mock data and three ba-lint schemas to the product-truth store. Requirements only; no implementation."
commits: 
  - "ee14c3282"
breaking: false
---

## Entry
