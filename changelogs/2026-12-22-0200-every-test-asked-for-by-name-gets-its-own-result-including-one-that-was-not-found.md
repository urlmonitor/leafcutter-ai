---
title: "Every test asked for by name gets its own result, including one that was not found"
date: "2026-12-22"
time: "02:00"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "Fast-lane delivery of 'Every test asked for by name gets its own result, including one that was not found'."
description: "Fast-lane build of TQ-700a-3 and TQ-700a-3-i (branch ac/tq-700-run-tests). A requested test that no file defines is reported not-run with reason not_collected, and the other requested tests still run. A requested test whose file fails to load is reported as an error with reason collection_error and the file's verbatim error. Files modified: scripts/ac_store/run_tests.py, scripts/ac_store/_rt_plugin.py."
breaking: false
---

## Entry
