---
title: "Docs for planner answers and lint findings in runs"
date: "2026-12-31"
time: "05:50"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "Two pages now describe how the technical planner's answer reaches the records in a run, and what a lint finding does at the gates of a build run."
description: "Follow-up docs for DK-900d-2-vi and DK-900b-1-ix. Files modified: docs/reference/technical-planner-role.md, docs/how-to/answer-or-cancel-a-waiting-run.md."
breaking: false
---

## Entry

The page on the technical planner now says that in a planning run it answers only with the contents of its fields, and that code writes them into the records. The page on waiting runs now says that the red and the green gate also run the commit's lint check on drafted Python files, who repairs a finding, and what to do when the check gives no verdict.
