---
title: "Planned: a wrong-version finish step that no longer loses finished work"
date: "2026-12-23"
time: "12:00"
type: manual
components:
  - testing_quality
  - build_orchestration
summary: "17 approved acceptance criteria (TQ-500g-1-xxi to TQ-500g-1-xxxvii) for a reliable wrong-version finish step, and known issues KI-ACS-20261223-vitest-cannot-start-on-windows and KI-BO-20261223-commit-step-cannot-end-a-timed-out-commit-on-windows."
description: "Planning and documentation only, no code changes. The criteria cover reading a reply with a warning line before it, the reply as a file, safe paths and ids, one overall time limit, progress lines, a kept answer, a throwaway copy for altered code, named halt causes and one re-run command. The new known issues record that every vitest run fails to start on Windows, and that the commit step cannot end a commit that runs past its time limit on Windows."
breaking: false
---

## Entry

A fast-lane run whose code and tests are green can still be lost at the wrong-version finish
step, for technical reasons: a warning line before the reply, a slow run, a declined command or
a lost answer. Four known issues with severity high record this.

The plan puts a framework-neutral part into the Python gate and a small change into the fast lane.
Deliberately altered code will run only in a throwaway copy outside the workspace, and a declined
step is reported as declined and not tried again. TQ-500g-1 holds the build order.

Two known issues are new. One was found while the tests were designed: the vitest launcher starts
`node_modules/.bin/vitest`, a shell script that Windows cannot start.

The other was found while this plan was committed: when a commit passes its time limit on Windows,
the commit step crashes and the commit keeps running in the background.
