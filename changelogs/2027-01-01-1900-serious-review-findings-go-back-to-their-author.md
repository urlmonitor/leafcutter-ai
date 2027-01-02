---
title: "Serious findings of the code review go back to their author"
date: "2027-01-01"
time: "19:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A build run no longer ends when its code review finds serious mistakes. The findings go back word for word, at most twice; then a person is asked."
description: "DK-900b-1-xviii."
breaking: false
---

## Entry

A serious finding on a test file of the run goes to the test writer, every other one to the coder, also one that names no file. Afterwards the checks and the code review run again on the new change. An author without a finding is not asked again. If another check sends the work back before the next review, the author gets its findings again together with the answer of that check.

After two returns the run waits at a new question, the code review gate, which holds all serious findings: `retry` reviews the same files again, `redraft` sends the findings back once more, `cancel` takes everything back.

Medium findings still only stand in the pull request. Runs that are stopped today can be continued; runs that already ended at a serious finding stay ended.
