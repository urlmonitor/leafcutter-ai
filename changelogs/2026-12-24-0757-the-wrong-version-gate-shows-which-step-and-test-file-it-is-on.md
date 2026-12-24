---
title: "While it runs, the wrong-version gate says which step and which test file it is on"
date: "2026-12-24"
time: "07:57"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The wrong-version gate writes progress lines, so a slow run can be told from a hung one."
description: "Fast-lane build of TQ-500g-1-xxv (branch fastlane/tq-500g-1-xxv). Built acceptance criteria: TQ-500g-1-xxv."
breaking: false
---

## Entry

The wrong-version gate used to be silent for many minutes while it ran. Its error stream now says when each step starts and ends and which test file is running, and adds a line after 57 seconds of silence with the seconds so far, the limit and how long ago a test last finished. Set `LEAFCUTTER_GATE_PROGRESS_FILE` to have the same lines appended to a file. Standard output still holds exactly one JSON object, and no line shows altered code.
