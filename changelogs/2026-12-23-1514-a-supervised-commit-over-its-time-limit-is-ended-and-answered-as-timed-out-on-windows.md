---
title: A supervised commit over its time limit is ended and answered as timed out on Windows
date: "2026-12-23"
time: "15:14"
type: manual
components: 
  - build_orchestration
summary: "On Windows, a commit that runs past its time limit is now stopped together with all the checks it started, and is reported as timed out."
description: "Fixes BO-4500a-4-x: the commit step ends the whole process tree with taskkill /F /T on Windows, with proc.kill() as the fallback; POSIX behaviour is unchanged. Adds one AC record and a test."
commits: 
  - f0a08d4844c304ed03af624819a03aa8972e267b
breaking: false
---

## Entry

On Windows, the supervised commit step could not end a commit that passed its time limit, because it
relied on a process-group call that Windows Python does not have. It now ends git and everything git
started, so no hook check keeps running, and answers that the step timed out. Linux and macOS behave as before.
