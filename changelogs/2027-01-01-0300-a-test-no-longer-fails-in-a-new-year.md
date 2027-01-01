---
title: "A test of the decision records no longer fails in a new year"
date: "2027-01-01"
time: "03:00"
type: manual
components:
  - decision_kernel
  - testing_quality
summary: "One test expected every approval to be from 2026 and failed on every pull request since 2027-01-01."
description: "tests/kernel/memory/test_decision_precedent.py compares the approval time with the current time. No program code changed. Refs DK-600c-1."
breaking: false
---

## Entry

The test that checks a person's approval on a decision record had the year 2026 written into it. It now checks that the approval was recorded at the time of the test run, so it also catches a wrong time within the same year. The program was correct and is unchanged.
