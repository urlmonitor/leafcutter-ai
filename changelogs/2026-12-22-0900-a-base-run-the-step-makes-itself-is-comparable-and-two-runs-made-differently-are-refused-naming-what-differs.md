---
title: "A base run the step makes itself is comparable, and two runs made differently are refused, naming what differs"
date: "2026-12-22"
time: "09:00"
type: manual
components: 
  - testing_quality
  - finalize
summary: "A before-and-after comparison is refused as runs_not_comparable, naming every differing fact, when the two runs were made differently; the step's own base run uses the workspace's interpreter so it compares cleanly."
description: "TQ-700b-2, TQ-700b-2-i (branch ac/tq-700-run-tests). _rt_compare checks interpreter path and version, strict, the requested selection (as a set) and the layout state before sorting; any difference refuses the comparison with reason runs_not_comparable and lists each differing fact with both sides' values. run_tests.py also accepts --base-answer FILE, a recorded base run, and makes its own base run with the workspace's interpreter."
breaking: false
---

## Entry

- A comparison of two runs that were not made the same way is refused with reason
  `runs_not_comparable`. The answer's `differing` list names every fact that differs, each with
  the base and current value: interpreter path or version, strict, the requested selection, or the
  layout (refused, or a prepared copy on one side only).
- The requested selection is compared as a set, so the same tests asked for in another order still
  compare. How the interpreter was found, and a fresh versus a rebuilt layout, are not differences.
- The base run the step makes itself (`--compare-base REF`) uses the workspace's own interpreter,
  so it compares cleanly with the current run.
- `run_tests.py --base-answer FILE` compares the current run with a recorded base run answer
  instead. An unreadable file, or giving both options, is refused as `request_invalid`.
