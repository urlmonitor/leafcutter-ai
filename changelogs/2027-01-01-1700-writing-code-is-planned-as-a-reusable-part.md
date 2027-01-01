---
title: "Writing code is planned as a reusable part of the build run"
date: "2027-01-01"
time: "17:00"
type: manual
components:
  - decision_kernel
summary: "Three approved requirements describe the code block: the coder with its green check, redrafts and question as one part that any flow can use. Nothing is built yet."
description: "DK-1300a-3, DK-1300a-3-i, DK-1300a-3-ii."
breaking: false
---

## Entry

The code block is the second reusable part after the test block. It takes the requirement, the workspace and the accepted tests, and hands back accepted code, tests that have to go back with the findings, or that the person cancelled. The build run is then put together from both blocks.

The package list already holds the four modules of the code block, because a Python build run may only write .py files.
