---
title: "A failing test for unfinished work is reported failed, even when the caller's environment would mask it"
date: "2026-12-22"
time: "05:08"
type: manual
components: 
  - testing_quality
  - ac_store
summary: "The test-run step's answer now says whether the tests really ran strict: strict is true only when every AC_ENFORCE_STRICT value seen inside the test session was \"1\"."
description: "TQ-700c-1, TQ-700c-1-i (branch ac/tq-700-run-tests). The run_tests.py plugin records the AC_ENFORCE_STRICT value present in the test process after collection and before each test; the answer's strict field is true only when every observed value is \"1\". When the tests saw another value, strict is false, the run outcome is error with reason strict_not_observed and a warning names the value seen."
breaking: false
---

## Entry

- The test-run step always starts the test session with `AC_ENFORCE_STRICT=1`, whatever the
  caller's environment says, so a failing test for a not-done AC is reported `failed` with its own
  message, never masked as an expected failure.
- The answer's `strict` field is now observed, not assumed. The step's plugin records the
  `AC_ENFORCE_STRICT` value inside the test process after collection and again before each test.
- If the project's own test configuration changes that value (for example a `conftest.py` that
  sets it to `"0"`), the answer has `strict: false`, outcome `error`, reason
  `strict_not_observed`, and a warning naming the value the tests saw.
