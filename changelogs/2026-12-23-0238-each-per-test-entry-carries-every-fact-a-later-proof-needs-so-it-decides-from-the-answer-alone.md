---
title: "Each per-test entry carries every fact a later proof needs, so it decides from the answer alone"
date: "2026-12-23"
time: "02:38"
type: manual
components: 
  - testing_quality
  - ac_store
summary: "Every per-test entry of the test-run step's answer now carries traceback_tail and rerun_command, and names the test function as defined in its source file."
description: "TQ-700g-2, TQ-700g-2-i and TQ-700g-2-ii (branch ac/tq-700-run-tests). A failed or errored entry gets the last lines of its traceback and an argument list that re-runs exactly that test through run_tests.py; the function name and covers tag are read from the file's syntax tree, so a decorator that renames the function no longer leaks its inner name."
breaking: false
---

## Entry

Each per-test entry in the answer of `run_tests.py` now holds everything a
later proof needs, so a consumer can decide from the answer alone.

- Every entry has the same keys. `traceback_tail` (the last 15 lines of the
  traceback, verbatim) and `rerun_command` are filled for failed and errored
  tests and are null otherwise.
- `rerun_command` is an argument list, never a shell string. It calls the step
  with the same test root and store and the entry's own node id as the only
  requested path, so running it reports exactly that test.
- Each case of a parametrised test is its own entry with its own `case_id`.
- The function name and the `# covers:` tag are read from the test file's
  syntax tree, inside the test's class when it has one. A decorator that does
  not keep the function's name no longer leaks its inner wrapper name, and a
  case id holding `::` does not cut the name.

Files: `scripts/ac_store/_rt_outcomes.py`, `_rt_plugin.py`, `run_tests.py`.
