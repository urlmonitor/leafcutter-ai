---
title: "A test declared a mutator that is handed the shared layout fails the run, by name"
date: "2026-12-14"
time: "13:00"
type: manual
components:
  - testing_quality
  - build_pipeline
summary: "The shared_reference_layout fixture now re-reads the shared_layout_mutator marker itself whenever it hands out the shared root. If a declared mutator ever receives the shared layout (a regression in the routing selector), the run exits non-zero and names each offender by node id instead of passing quietly. Correct routing is unchanged."
description: "scripts/suite_performance/pytest_shared_reference_layout.py (independent marker re-check on the reader route, _misrouted_mutator_nodeids, pytest_sessionfinish sets the exit status and prints 'MISROUTED MUTATOR <nodeid>'); tests unit_tests/suite_performance/test_tq_600a_2.py (misroute fails the run, negative control, one private root per mutator, routing by declaration not file name). TQ-600a-2."
commits:
breaking: false
---

## Entry

If a test marked `shared_layout_mutator` is ever handed the shared reference layout, the
test run now fails and prints `shared-layout-routing: MISROUTED MUTATOR <node id>` for each
such test. Before, nothing checked this: a broken routing decision would have let a mutating
test corrupt the layout every reader shares, and the run would still have passed. Tests that
are routed correctly see no difference.
