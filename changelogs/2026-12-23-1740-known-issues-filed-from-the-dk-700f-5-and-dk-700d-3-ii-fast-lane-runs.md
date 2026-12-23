---
title: "Known issues filed: thirteen defects seen during the DK-700f-5 and DK-700d-3-ii fast-lane runs"
date: "2026-12-23"
time: "17:40"
type: manual
components:
  - build_orchestration
  - testing_quality
  - decision_kernel
summary: "Eight new known issues and five new sightings on existing ones, from the 2026-12-23 fast-lane runs DK-700f-5 and DK-700d-3-ii on Windows: workspace-maker time limits, the debris a killed git command leaves, a pruned fetch failing on 155 refs, re-ensure refusing on a stale base, the wrong-version sweep measuring at HEAD, a hanging wrong version, and two DK-700f-5 review follow-ups in the BA lint loop. A new decision-kernel register holds the last two."
description: "Documentation only: five new files under docs/known-issues/build-orchestration/, one under docs/known-issues/testing-quality/, a new docs/known-issues/decision-kernel/ register with two entries and its index, a README row for it, new sightings added to five existing build-orchestration entries, and the recounted index totals (build-orchestration Open 124, testing-quality Open 43, decision-kernel Open 2). No code changes."
breaking: false
---

## Entry

The two fast-lane runs on 2026-12-23 hit thirteen defects. Each is now on file, so none is lost.

New entries:

- The workspace maker's fixed time limits (60 s per git command, 300 s for the bootstrap build)
  are too short on Windows for a pruned fetch, the first checkout and the build (one entry for
  both limits).
- A git command killed at that limit leaves lock files and half-written files that make every
  later request fail. BO-4300d-2-iv already clears ref locks in a half-made workspace; the index
  lock, the half-written files and ready workspaces are not covered.
- A pruned fetch in the main checkout failed on about 155 refs, while prune and fetch run
  separately worked. The cause is not established.
- A re-ensure never fast-forwards an existing branch, but refuses when `base_is_fresh` is false.
- The wrong-version gate's sweep measures against `HEAD`, so tests committed earlier in the same
  work count as existing tests.
- A wrong version that removes a loop's stop condition hangs tests with no call cap, and the run
  reads `not_run` after the full 330 s budget.
- Decision kernel, from the DK-700f-5 review: the specialist's time limit also pays for the
  snapshot and the lint (M-1), and a repair-manifest conflict after publishing leaves a false
  `accepted` on the next run (M-2).

New sightings on existing entries: the backslash-stripped Windows path in the fast lane's
commands, the sweep timing out on a slow test file, new modules placed in folders at the density
cap, and absolute local paths in the fast-lane changelog entry.
