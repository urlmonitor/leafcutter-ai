---
title: "The gate reads the one JSON object in test-breaker's reply when a platform line stands before it, keeps that line in its result, and still refuses a reply with none or two"
date: "2026-12-24"
time: "01:44"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "Fast-lane delivery of 'The gate reads the one JSON object in test-breaker's reply when a platform line stands before it, keeps that line in its result, and still refuses a reply with none or two'."
description: "Fast-lane build of TQ-500g-1-xxi (branch fastlane/tq-500g-1-xxi). Built acceptance criteria: TQ-500g-1-xxi. Files modified: scripts/build_orchestration/_wvw_reply.py, scripts/build_orchestration/_wvw_write.py, scripts/build_orchestration/wrong_version_writer.py, docs/reference/wrong-version-runs.md."
breaking: false
---

## Entry

The wrong-version gate used to refuse test-breaker's reply when a platform line, such as a security warning, stood before the JSON object. It now reads the one object and keeps the text before it word for word as `preparer_notice` in the writer's result. The notice never passes or fails the work. A reply with no object, a cut-off object, an object inside a list, or two objects is still refused.
