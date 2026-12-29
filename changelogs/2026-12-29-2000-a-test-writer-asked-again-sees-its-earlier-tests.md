---
title: "A test writer asked again sees its earlier tests"
date: "2026-12-29"
time: "20:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "When the build run asks the test writer again, the writer now gets the text of its earlier test files and repairs them."
description: "write_failing_tests hands the latest test draft over as previous_tests, read from the run's own folder (DK-900b-1-iv)."
breaking: false
---

## Entry

Until now a test writer asked again had the check's answer but not the files it had written, and could make the same mistake again.

- After a failed green check, a refused red check or a chosen redraft, the writer is given the full text of every file of its latest test draft, each under its path, with its line breaks.
- It is asked to repair what the answer shows is faulty, to leave the rest as it is and to give every file again.
- The first test draft of a run is given no earlier files. The coder's redraft is unchanged.
- A draft file that is no longer in the run's folder is left out. A run stopped before this change can be continued and finds its drafts.
- The earlier files count against the step's token allowance and are not cut short.
- As for every step input, a line of a file that starts with `## ` is given with one space in front.
