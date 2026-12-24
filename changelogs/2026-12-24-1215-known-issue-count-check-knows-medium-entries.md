---
title: "The check on the known-issue count knows medium entries"
date: "2026-12-24"
time: "12:15"
type: manual
components: 
  - testing_quality
summary: "The tests that compare the testing-quality register's count line with its folder now count the medium entries too."
description: "Repairs main after PR #1617, which corrected the count line while the test helper still ignored medium entries. Four tests failed for every open pull request."
breaking: false
---

## Entry

The testing-quality register states how many known issues are open. PR #1617 added the three medium entries to that line. The test helper that compares the line with the folder knew only blocker, high and low, so four tests failed on main. The helper now counts medium entries as well, and a medium entry missing from the line is reported.
