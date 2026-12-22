---
title: "A run pointed at a deliberately altered copy reports that copy as the code it checked, and repeats exactly"
date: "2026-12-22"
time: "04:26"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "run_tests.py takes --code-root: the tests import that copy's scripts/, the answer names it as code_root, and the same request twice gives the same answer apart from run id and duration."
description: "TQ-700d-4 (branch ac/tq-700-run-tests). run_tests.py accepts --code-root naming a directory; the session imports that copy's scripts/ ahead of the workspace's own, the answer reports it as code_root, the workspace's prepared-copy staleness check is skipped for it, and object memory addresses in failure messages are normalised so a repeated request gives an equal answer."
breaking: false
---

## Entry

- `run_tests.py --code-root <dir>` runs the tests against a named copy of the code, for example
  one a wrong-version run altered on purpose. The tests import `<dir>/scripts` before the
  workspace's own code, and the answer names `<dir>` as `code_root`. A path that is not a
  directory is refused as `request_invalid`.
- The workspace's own source and prepared copy are left untouched by such a run.
- Failure messages no longer carry object memory addresses (`at 0x…` becomes `at 0x0`), so the
  same request twice gives answers that differ only in run id and duration.
