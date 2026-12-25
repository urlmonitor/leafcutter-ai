---
title: "One command closes every parent above finished requirements, level by level"
date: "2026-12-24"
time: "09:00"
type: manual
components:
  - ac_driven_dev
  - ac_store
summary: "close_finished_parents.py --from ID climbs from finished requirements to the goal and closes each parent that is done and proven."
description: "ACD-600c-2 and ACD-600c-2-i. New options --from, --report-only and --only. One run reads the store and the test tree once and keeps test results, instead of starting again for every parent."
breaking: false
---

## Entry

`close_finished_parents.py --from ID[,ID...]` starts at finished requirements and closes the
parents above them, the lowest first. The climb stops at a parent that stays open, and the answer
names the reason.

- `--report-only` changes nothing and names the parents the same run would close. It counts the
  given requirements as done, even when they still read todo.
- `--only ID[,ID...]` closes only the parents named.

A parent with a failing test of its own stays open in both forms. One run reads the store and the
test tree once and runs each linked test at most once.

Nothing calls the command automatically yet. The fast lane and finalize follow with ACD-600c-3
and ACD-600c-4.
