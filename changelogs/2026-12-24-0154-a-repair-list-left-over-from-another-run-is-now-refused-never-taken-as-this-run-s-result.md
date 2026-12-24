---
title: "A repair list left over from another run is now refused, never taken as this run's result"
date: "2026-12-24"
time: "01:54"
type: manual
components: 
  - decision_kernel
summary: "The criteria-writing run now stops with a refusal when its output folder holds a repair list that is not its own, instead of reporting success."
description: "Fix for DK-700f-5-v in kernel/standalone_agent/ba_lint/ba_lint_loop.py: a repair-manifest.json already present before a round is rejected before anything is published or accepted. On resume, an existing manifest counts as complete only if its repairs equal those of the accepted round; otherwise the run is rejected. Adds a test file under dk_700f_5 and the acceptance criteria record."
commits: 
  - d3257b1ab
breaking: false
---

## Entry

The run checks the output folder for `repair-manifest.json` before drafting or correcting. A refusal for a manifest that does not match does not mark the accepted round as rejected.
