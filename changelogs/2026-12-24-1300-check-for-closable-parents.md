---
title: "One command names every parent requirement that can be closed"
date: "2026-12-24"
time: "13:00"
type: manual
components:
  - ac_driven_dev
  - ac_store
summary: "find_closable_parents.py names the open parents whose children are all done and proven, and the parents it could not judge."
description: "ACD-600c-5 and ACD-600c-5-i. A read-only report over the whole store. It changes nothing, and no commit or CI job depends on it. One unreadable record no longer stops the judgement of the other parents."
breaking: false
---

## Entry

`find_closable_parents.py` checks every open parent requirement and prints:

- each parent that can be closed, with its file, and the parent it waits for if there is one
- each parent it could not judge, with the unreadable record and the error
- how many open parents were judged and how many were not

It changes no file. To close the parents it names, use `close_finished_parents.py`.

A record that is broken YAML, is not UTF-8 text or holds an impossible date no longer stops the
run. The exit code is 0 when parents were judged, 1 when nothing could be judged (for example, the
test tree is missing) and 2 for wrong arguments.
