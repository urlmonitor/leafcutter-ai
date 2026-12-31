---
title: "The wrong-version gate has one overall time limit"
date: "2026-12-25"
time: "23:58"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The gate's finish step now has one time limit for all its steps, answers when it is reached, and leaves no test process running."
description: "wrong_version_gate.py finish takes --limit-seconds (default 3600) for all inner steps together. The answer gains outcome, limit_seconds and timed_out. Test runs and inner steps are started through a guard program that ends the whole process tree. TQ-500g-1-xxiv."
breaking: false
---

## Entry

The finish step used to give each of its four inner steps an hour of its own, and one slow test file was cut after 330 seconds. It now has one limit for everything, 3600 seconds unless `--limit-seconds` sets another.

- A slow test file is judged on its result as long as the overall limit allows it.
- When the limit is reached, the gate answers within 30 seconds. The answer says that it timed out, names the step and the test file, and lists the wrong versions already decided. It does not pass.
- When one run hangs, only that run is stopped and reported as not run. The later wrong versions are still run, and the work does not pass.
- After the answer, no test process the gate started is still running.
- The answer states the limit in `limit_seconds`, so a step that waits for the gate can wait longer than it.
