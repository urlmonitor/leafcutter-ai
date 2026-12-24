---
title: "Known issues found while building the finish-step criteria"
date: "2026-12-24"
time: "06:15"
type: manual
components:
  - build_pipeline
  - testing_quality
  - build_orchestration
summary: "Files two known issues and adds one occurrence from the TQ-500g-1-xxi and TQ-500g-1-xxxvi builds."
description: "New: the agent card build resolves the same sources again and again; the live-lane tests' stand-in database can accept a second connection. New occurrence on KI-BO-20261104: a finish step cut short left a wrong version in the source file, and the lane did not report it."
breaking: false
---

## Entry

Two defects seen while building the finish-step criteria are now filed: the agent card build repeats the same source lookups, and a live-lane test fails now and then because its stand-in database can accept a second connection. The known issue about the wrong-version finish step gains an occurrence with a warning: after a halt at that step, run the runner's `recover` command before committing, because a wrong version can still be in the source file.
