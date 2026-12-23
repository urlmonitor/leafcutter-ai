---
title: The build-sharing timing check compares two different runs again on main
date: "2026-12-23"
time: "14:22"
type: manual
components: 
  - testing_quality
summary: "Repairs a test-suite speed check that, once on main, was timing the same code twice; it now measures with and without build sharing in the same checkout. Tests only, no change to the product."
description: "1 commit, bug fix (TQ-600a-9-iv): the TQ-600a-9 timing test takes its sharing-off baseline from the current checkout instead of a git merge-base checkout, with a new regression test."
commits: 
  - "56bae05bf13be4c5b5556ccfade3a5f409170055"
breaking: false
---

## Entry

The build-sharing timing check (TQ-600a-9) took its sharing-off baseline from a checkout of
`git merge-base HEAD origin/main`. That commit predates the sharing change only on the original
feature branch. On main the merge-base is HEAD, so both timed runs executed the same code with
sharing on.

Both runs now use the current checkout. The baseline run loads a small generated pytest plugin that
finishes the shared build fixture after every test, so each of the four tests rebuilds. The test
checks from the execution log that the baseline started 8 builds and the shared run 2, so a baseline
that silently stops unsharing fails before any time is compared. The two-thirds ratio, the test name,
the `timing_ratio` marker and the `_MANUAL` suffix are unchanged.

A new regression test, `unit_tests/suite_performance/test_tq_600a_9_iv.py`, covers the new criterion
without real builds or wall-clock assertions.
