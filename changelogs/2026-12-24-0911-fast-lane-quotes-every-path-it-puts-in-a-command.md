---
title: "In the fast lane a path with spaces or backslashes reaches every command whole, and an id or path with shell characters halts the run before any command"
date: "2026-12-24"
time: "09:11"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "A workspace path with spaces or backslashes reaches every fast-lane command whole, and unsafe ids or paths halt the run."
description: "Fast-lane build of TQ-500g-1-xxx (branch fastlane/tq-500g-1-xxx). Built acceptance criteria: TQ-500g-1-xxx. Files modified: templates/workflows-js/fast-lane-ship.js."
breaking: false
---

## Entry

The fast lane used to put the workspace path into its commands without quotes, so a path with spaces or backslashes could arrive broken. Every path is now double-quoted and uses forward slashes. The run's AC id, the workspace path and the ids of the build set are checked first: a value with shell characters ends the run with status `input_refused` before any command carries it, and the message quotes the value unchanged.
