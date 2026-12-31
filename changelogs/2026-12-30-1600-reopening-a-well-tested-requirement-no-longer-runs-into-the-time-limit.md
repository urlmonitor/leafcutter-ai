---
title: "Opening a finished requirement again no longer runs CI into its time limit"
date: "2026-12-30"
time: "16:00"
type: manual
components:
  - testing_quality
summary: "The check against reopening a requirement runs its covering tests together instead of starting pytest once per test."
description: "Tests of one file share a run and four files run side by side; only a plain pass there counts, everything else is judged alone as before. A failing test costs two more runs."
breaking: false
---

## Entry

When a finished requirement is opened again, a check looks for covering tests that fail now. It started pytest once per covering test. With the 55 tests of DK-900b-1 that took about 14 minutes, and the test of the check has a limit of 15.

- The covering tests of one file now run in one process, with up to four files side by side. The same case takes a little over five minutes on four processors.
- The verdicts are as strict as before. Only a pass in a joint run that ended cleanly is believed. A test that failed, was skipped, gave no result or would come close to the time limit in a run of its own, shared fixtures included, is judged alone, as before, and so is every test of a run that broke off, timed out or could not start.
- When a test fails, it is judged alone and the others of its file run together once more.
- Two differences remain. A test that fails alone but passes after other tests of its file is no longer reported; in the test suite it passes as well. Nor is a test that passes only while another covering file runs beside it.
