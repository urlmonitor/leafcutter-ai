---
title: "ACs: DK-900 build route follows the hardened sixteen-step stage A order"
date: "2026-12-23"
time: "12:07"
type: manual
components:
  - decision_kernel
summary: "Resolves the five DK-900/DK-1000 criteria conflicts left open by the ADR-084 Amendment 1 alignment: the build route runs the hardened fast-lane-ship stage A order of sixteen steps (four model steps), a failed red gate gets one redraft and then the failure gate, the commit set is fixed, nothing_to_commit completes, and leafcutter answer returns at once. Requirements and mock data only; no behaviour change yet."
description: "Amends 18 DK-900/DK-1000 AC records and re-authors the two build runs in the standalone-agent-runner mock dataset (v7) to match."
commits:
breaking: false
---

## Entry

The DK-900/DK-1000 alignment with ADR-084 Amendment 1 left five criteria that still contradicted the
amendment or ADR-086 §5.1 and §7.3. The BA resolved them with the user's decisions of 2026-12-23,
and fixed every record that quoted the old shape in the same change. Every changed record carries
an amended_by entry.

- **Sixteen stage A steps (DK-900b-1).** The build route follows the hardened fast-lane-ship order:
  assemble context, write failing tests, red gate, implement, green gate, review, changelog entry,
  knowledge staging, prepare wrong versions, wrong-version check, mark done, commit, catch up with
  main, push, and two merge-watch steps. Four steps call a model and twelve are code. The fixed
  70,100-token total is gone: the run total must equal the sum of the four model steps' usage.
- **Red gate (DK-900b-1-ii).** A failed red gate gets one automatic redraft of the tests, then the
  M2 failure gate with retry, redraft and cancel. The example now uses the real gate's rule (it passes
  when at least one new test is red): all three new tests already pass at baseline, reason
  `all_new_tests_green_at_baseline`.
- **Commit (DK-900b-3, b-3-i).** The commit set is the reported files, the changelog entry and the
  claimed AC record, and nothing else. A hook failure engages the named specialist once, then
  re-offers the same commit, then M2. A refusal is an M3 restartable stop. nothing_to_commit skips
  push and merge watch and completes.
- **leafcutter answer (DK-1000c-2).** The command records the answer, prints the resumed run id and
  how to read its status, and returns; the detached worker carries the run on.
- **Restartable stops (DK-900e-3).** A run "stops" rather than "ends"; a resumable failed stop is
  reported with its resume command, not as the end of the run (ADR-084 Amendment 1 §9.7).
- **Ripple.** DK-900, DK-900b, b-1-i, b-4, b-5, DK-900c, c-1, c-2, c-3, c-5, e-2 and e-5 now
  describe the sixteen-step run, its four model steps and usage records, and a red-gate failure that
  waits at the failure gate instead of ending the run.
- **Mock data (standalone-agent-runner v7).** gr-build-0301 has sixteen node runs with four usage
  records (illustrative figures) and a commit step carrying the commit set. gr-build-0311 now waits at
  the failure gate after a redraft attempt, with GraphRun.failure holding the M2 NodeFailure. New
  fields: GraphRun.failure, GraphNodeRun.attempt, commit_set and gate_answers.
