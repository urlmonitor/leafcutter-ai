---
title: "The fast lane closes finished parents before its commit"
date: "2026-12-24"
time: "17:11"
type: manual
components:
  - ac_driven_dev
  - build_orchestration
summary: "A parent requirement whose last child a fast-lane run finishes is closed in the same commit, and put back when the run stops before that commit."
description: "ACD-600c-3 and ACD-600c-3-i. fast_lane.py mark_done closes the finished parents above what it marked done, and release restores them. The lane's result lists the parents closed and left open."
breaking: false
---

## Entry

When a fast-lane run marks its requirements done, it now also closes the parents above them that
are done and proven. A parent reaches main in the same pull request as its last child.

- The lane's result lists `closed_parents` and `open_parents`, with the reason for each open one.
- If the run stops before its commit, for example because a hook refused it, `release` puts the
  parents back byte for byte. This also works when the run was killed while closing parents.
- A parent that cannot be put back is named in `unrestored_parents`, in the lane's result and on
  stderr. If the run cannot tell which parents are affected, `restore_error` holds the cause.

A problem while closing parents never fails the build itself. It is named in the answer.
