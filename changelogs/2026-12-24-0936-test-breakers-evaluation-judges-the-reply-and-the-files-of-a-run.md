---
title: "test-breaker's evaluation judges a recorded run by the files it produced and the reply it gave, and fails every run that breaks the reply-file rules or never called the model"
date: "2026-12-24"
time: "09:36"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The evaluation of the wrong-version preparer checks each recorded run by its reply and the files it produced."
description: "Fast-lane build of TQ-500g-1-xxxvii (branch fastlane/tq-500g-1-xxxvii). Built acceptance criteria: TQ-500g-1-xxxvii."
breaking: false
---

## Entry

The evaluation of test-breaker, the agent that prepares wrong versions, can now judge a recorded run by the reply it gave and the files it produced. Six new checks fail a run that breaks the rules for the reply file, changes another file, gives a verdict on the tests, or never called the model. No evaluation rows use the checks yet.
