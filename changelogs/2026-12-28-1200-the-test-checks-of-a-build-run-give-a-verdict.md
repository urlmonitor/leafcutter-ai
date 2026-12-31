---
title: "The test checks of a build run give a verdict on Windows"
date: "2026-12-28"
time: "12:00"
type: manual
components:
  - build_orchestration
  - testing_quality
summary: "After a failing test the AC plugin reads one record instead of the whole store, the checks no longer stop on a test process's output, and the wrong-version check lists the changed files without reading every file again."
description: "DK-900b-1. Faster status lookup, UTF-8 pytest children, and the changed-file list read once in the copy against the commit pinned before copying."
breaking: false
---

## Entry

The red gate, the green gate and the wrong-version check of a build run could end without a verdict. Their decisions are unchanged.

- After a failing test the AC enforcement plugin reads the record `<id>.yaml` only. It reads the whole store when there is not exactly one such file, or the file cannot be read or parsed, is no mapping or holds another id. One difference: if `<id>.yaml` exists once and a file with another name holds the same id, `<id>.yaml` now wins. `check-identifier-uniqueness` refuses a change that gives two records one id.
- The pytest child processes of the checks run in UTF-8 mode, and their output is read as UTF-8 with replacement of bytes that are not.
- The wrong-version check reads the list of changed files once, in the throwaway copy, against the commit pinned before copying, and no longer reads every file again to do so. A change that keeps a file's size and has its modification time set back to the old second is not listed, on Linux as on Windows.
