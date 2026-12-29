---
title: "Faulty tests go back to the test writer once"
date: "2026-12-29"
time: "18:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "When new code changes nothing about how the tests fail, the build run has the tests drafted again once, with the error texts, instead of waiting for a person."
description: "The green check of the build run compares its failures with those of the check before (DK-900b-1-iii). The signatures of the red and the green check now agree in projects without pytest settings, too (BO-2400a-4-v)."
breaking: false
---

## Entry

Until now a build run whose first tests were faulty stopped for a person after two code drafts.

- When the same tests fail as at the check before, each exactly as it did then, although the coder changed more than comments, the test writer drafts the tests again and is told the error texts.
- The red check judges the new tests on the unchanged code. When it accepts them, the coder's latest draft is put back without a model call and the green check runs again.
- This happens at most once in a run and does not use up the coder's own redraft. In every other case the coder drafts again or the run asks a person, as before.
- A check a person has run again on the same files sends nothing back, also in a run that was started before this change.
- The green check starts pytest in the folder of the tests when the project has no pytest settings file, the red check in the project folder. One failure then had two signatures. `test_line`, `raised_at` and `signature` now name files relative to the repository in both.
- A signature now also holds a short hash of the whole error text, in which only the run's own folders and object addresses are masked. Before, two failures with the same first line, or with two different paths in it, counted as the same.
- The red check now also gives the error text of an older covering test that failed.
- A run that was started before this change and stopped cannot be continued with `resume` (its route has changed). At a question it can still be answered, also with cancel.
- Without a signature for each failing test (for example Vitest tests) the run goes on as before.
- A failure text that changes with every run (for example a printed set, or the id of a `MagicMock`) gives another signature each time. The tests then do not go back; the coder drafts again or the run asks a person, as before.
