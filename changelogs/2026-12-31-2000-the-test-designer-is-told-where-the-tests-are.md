---
title: "The test designer is told where the existing tests of the changed files are"
date: "2026-12-31"
time: "20:00"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "The design pre-pass searches for the tests of the declared files, the designer reads the best of them with their helpers, and a new subfolder next to them is accepted."
description: "DK-900d-1-x."
breaking: false
---

## Entry

The pre-pass of the test design guessed test folders from the names of the declared files' folders. A planning run for a change to the build run put all thirteen planned tests into a folder whose helpers cannot drive a build run.

The pre-pass now searches the project's test files and lists up to four tests that import, name or mention a declared file, with the helpers they use. The test designer of a planning run is sent them, within a bound, after the declared files. The check of the test design now accepts a new folder directly below the folder of such a test.

A pre-pass report taken before a matching test changed no longer matches; run the pre-pass again.
