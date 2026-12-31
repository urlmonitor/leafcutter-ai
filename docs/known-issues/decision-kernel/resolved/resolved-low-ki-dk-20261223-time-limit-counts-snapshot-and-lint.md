---
title: "KI-DK-20261223-time-limit-counts-snapshot-and-lint — the standalone agent's limits.seconds is measured from admission, so in the BA lint loop the snapshot clone and the lint run count against the specialist's time limit, and a valid draft can be rejected as over time"
description: "medium — runner.py starts the clock at admission (:149) and validate_candidate rejects the candidate when monotonic() - started >= limits.seconds (:222). In the generic graph the BA lint loop's pre-node hook clones the AC store snapshot (ac_snapshot.py:196-202) and its post-validator hook stages and lints the draft (ac_lint.py:168), both between admission and validation (graph/factory.py:262-270). Their time counts against limits.seconds, while the provider was told the time left at admission (runner.py:187). DK-700f-5 review follow-up M-1, verified by reading the code; no over-time rejection has been observed."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-24'
components:
  - decision_kernel
related_docs:
  - docs/known-issues/decision-kernel.md
  - docs/architecture/components/decision-kernel.md
  - docs/known-issues/decision-kernel/resolved/resolved-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md
---

# KI-DK-20261223-time-limit-counts-snapshot-and-lint — the specialist's time limit also pays for the snapshot and the lint

> Filed 2026-12-23. Index: [decision-kernel.md](../../decision-kernel.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Fails closed: an over-time candidate is rejected, never published. But the
  limit an assignment sets for the specialist is partly spent by the loop's own checks, so a
  correct draft can be rejected as "Assignment time limit exceeded", and the time the provider is
  given is not the time it really has.
- **Status:** **RESOLVED 2026-12-24** by `DK-700f-4-vii`: `graph/factory.py` `run()` measures the wall-clock time of the pre-node and post-validator hook phases and moves the admitted run's start later by that time before `stages.validate()`, so the graph's own checks no longer spend `limits.seconds`; a provider call that by itself exceeds the limit is still rejected. Verified by `unit_tests/standalone_agent/dk_700f_4/test_dk_700f_4_vii_time_limit_excludes_hooks.py`, red without the fix and green with it under `AC_ENFORCE_STRICT=1`. Originally review follow-up **M-1** of `DK-700f-5` (PR #1583).
- **Occurrences:** 0 observed failures. Found in review and verified by reading the code.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`):
  - `kernel/standalone_agent/runner.py:149`: `started = monotonic()` at the start of
    `admit_assignment` (`:131`).
  - `kernel/standalone_agent/runner.py:183-188`: the time left is computed once at admission and
    handed to the provider as `LiveContext.seconds`.
  - `kernel/standalone_agent/runner.py:222-223`, `validate_candidate`: rejects with
    "Assignment time limit exceeded" when `monotonic() - admitted.started >= limits.seconds`.
  - `kernel/standalone_agent/graph/factory.py:262-270`: the pre-node hooks, the provider call and
    the post-validator hooks all run before `stages.validate()`.
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:131-135` (pre-node `pin`: opens the snapshot,
    a `git clone` at `ba_lint/ac_snapshot.py:196-202`) and `:137-155` (post-validator
    `lint_batch`: stages the drafts and runs `ac_lint.lint`, `ba_lint/ac_lint.py:168`, which runs
    the commit-hook checks in the snapshot).

## Mechanism

The limit is one wall-clock window from admission to validation. Before the lint loop existed,
only admission reads and the provider call fell in that window. The loop adds a full clone of the
workspace and a run of the AC hooks to the same window, on both rounds.

## Detection

A lint-loop round rejected with "Assignment time limit exceeded" whose provider call itself took
less than `limits.seconds`; compare the round's provider usage time with the limit.

## Fix direction (decided 2026-12-24: exclude the hook time, no separate budget)

- Measure `limits.seconds` around the provider call only, or give the loop's own steps a separate
  budget.
- Or start the clock after the pre-node hooks and stop it before the post-validator hooks, and say
  in the evidence how long the checks took.
