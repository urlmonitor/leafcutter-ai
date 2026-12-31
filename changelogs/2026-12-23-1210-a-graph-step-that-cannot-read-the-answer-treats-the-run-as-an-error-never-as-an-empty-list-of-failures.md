---
title: "A graph step that cannot read the answer treats the run as an error, never as an empty list of failures"
date: "2026-12-23"
time: "12:10"
type: manual
components: 
  - testing_quality
  - build_orchestration
  - finalize
summary: "One shared reader turns an unreadable test-run reply into outcome error / answer_unreadable with the raw text, instead of an empty failure list."
description: "TQ-700g-3. New scripts/ac_store/run_tests_answer.py: read_answer() reads the test-run step's reply; an empty, truncated, traceback-only or otherwise invalid reply gives outcome error, reason answer_unreadable and the raw reply, with no failing list and no per-test fields. call_step() runs run_tests.py as a subprocess without a shell and reads its answer the same way. The script is deployed through AC_STORE_DEPLOY_MAP."
breaking: false
---

## Entry

**Testing quality — reading the test-run answer (TQ-700g-3)**

Before this change, a post-merge test reply that could not be parsed fell back to
`failing_tests: []`, and triage then answered "blocks finalization: false". That is
catalog defect 2.

`scripts/ac_store/run_tests_answer.py` is now the one reader every graph step uses:

- A reply that is empty, cut short, only a traceback, carries extra text around the JSON,
  or names an outcome or reason outside the step's closed vocabularies gives
  `{"outcome": "error", "reason": "answer_unreadable", "raw_reply": <the reply>}`.
  The failing-list and per-test keys are absent, not empty, so no consumer can read the
  result as "nothing failed".
- A well-formed answer is returned as-is, with its per-test entries typed.
- `call_step(args)` runs `run_tests.py` with an argument list and no shell, then reads
  its standard output through the same reader.
- Run as a command, it reads one reply from standard input, prints the result as one
  JSON object and exits with the step's exit status for that outcome.

The script is registered in `AC_STORE_DEPLOY_MAP`, and the tests drive the deployed copy
from the shared reference layout.
