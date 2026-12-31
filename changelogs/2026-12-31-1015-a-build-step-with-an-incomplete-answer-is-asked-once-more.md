---
title: A build step whose answer is incomplete is told what is missing and asked once more
date: "2026-12-31"
time: "10:15"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: "A build run no longer stops when a test writer, coder or page author gives an incomplete answer once."
description: "Builds DK-900b-2-ix. Files modified: kernel/standalone_agent/errors.py, kernel/standalone_agent/runner.py, kernel/standalone_agent/families/build_authors.py, kernel/standalone_agent/families/build_checks.py, kernel/standalone_agent/families/build_family.py, docs/architecture/adrs/amendments/ADR-084/amendment-4-answer-shape-by-schema.md."
breaking: false
---

## Entry

A build run stopped because the test writer listed three files and gave a text for a fourth, empty one. Such an answer is still refused, but the step is now asked once more by itself and told what was wrong, with the names of the files. The same holds for an answer that lacks a required part and for a file that is empty, breaks off, does not name its requirement or holds no test. A second refused answer stops the run as before. An answer that names a forbidden place, claims a test run or came too late is not asked for again, and nothing is filled in or dropped.
