---
title: "New command closes a parent requirement when all its children are done and proven"
date: "2026-12-24"
time: "03:30"
type: manual
components:
  - ac_driven_dev
  - ac_store
summary: "close_finished_parents.py --parent ID closes one parent requirement, or leaves it unchanged and says why."
description: "ACD-600c-1, -1-i, -1-ii and -1-iii. New command close_finished_parents.py and library parent_rollup.py. A deprecated child no longer blocks or proves its parent in the shared done check."
breaking: false
---

## Entry

`close_finished_parents.py --parent ID` closes a parent requirement when every live child is
done and proven. Otherwise the parent stays byte-identical and the answer names the reason, for
example the child that is still open. A child the parent does not list counts as well.

A deprecated child no longer blocks its parent and no longer proves it, at commit time and in
CI. A parent whose children are all retired or deprecated needs proof of its own.

Nothing calls the command automatically yet. The fast lane and finalize follow with ACD-600c-3
and ACD-600c-4.
