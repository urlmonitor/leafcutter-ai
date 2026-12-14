---
title: "Build routes stop throwing away finished tickets at the wrong-version step"
date: "2026-12-10"
time: "12:00"
type: manual
components:
  - build_orchestration
  - testing_quality
summary: "Three ways an epic batch of /build-feature lost a wave of finished work at the wrong-version step, all seen in one adopter run. A lost reply from the command runner was read as the gate refusing; it is now asked for once more and, if still lost, reported as a relay failure with the runner's exit status and stderr. Edits a coder made to existing tests after the test writer's sweep list stopped the ticket at the very end; they now go back to test-writer to sweep and record, and the check runs again. A ticket that halted with unlisted test edits left in the shared worktree made every later ticket of a serial batch fail the same check; those later tickets are now withheld, untouched, with the files named. The wrong-version block of build-feature.js and build-ticket.js is now one shared source."
description: "TQ-500g-1-xx (new): wvStep retries an executor reply without a readable JSON answer once; a second one halts with wrong_version_relay_failure true. TQ-500g-3-vii (new): wvRuns hands a finish that stopped at the sweep on unlisted edits to test-writer (label <route>-wv-sweep-handback) and re-runs finish once on ok; any other answer halts at step sweep-handback. TQ-500g-3-vi (new): build-feature.js reads a halted ticket's leftovers before the next chunk; consumer_sweep.py gains an `unlisted` step (no runs), and any unlisted existing-test edit (or an unreadable answer) withholds every later ticket (withheld_by_leftover_test_edits). The wrong-version block moved to templates/workflows-js/_shared/wrong-version-steps.js (WRONG-VERSION-STEPS markers); the test harnesses fill every empty shared-block pair. Docs: wrong-version-runs.md, consumer-test-sweep.md. Tests: unit_tests/workflows/test_tq500g1xx_relay_retry_and_sweep_handback.py, unit_tests/workflows/test_tq500g3vi_serial_leftover_test_edits.py, unit_tests/build_orchestration/test_tq500g3vi_sweep_unlisted_step.py."
commits:
breaking: false
---

## Entry

The checks a build route runs just before it commits could throw away finished tickets for
reasons that were not about those tickets. A lost answer from the command runner now gets one more
try and is reported as a relay failure, not as the check refusing. Edits a coder made to existing
tests are handed back to the test writer to review and record instead of stopping the ticket. And
when one ticket stops with such edits left behind, the tickets after it wait, untouched, instead of
each failing on edits they did not make.
