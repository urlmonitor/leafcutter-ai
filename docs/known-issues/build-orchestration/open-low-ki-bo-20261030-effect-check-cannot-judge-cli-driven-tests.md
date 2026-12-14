---
title: "KI-BO-20261030-effect-check-cannot-judge-cli-driven-tests — the wrong-version effect check (TQ-500g-1-xiv) traces only the pytest process, so a test that runs the code under test in a child process is never judged reached or not reached"
description: "low — since fde974ed6 a test that starts a child process keeps its run-decided verdict, with 'run-or-not-run could not be traced for a child process the test started'. That is safe, but most behavioural tests in this repository drive a real CLI as a child process, so for them the effect check (and TQ-500g-1-xiii's check (d) on pins) never applies, and a no-op alteration they do not reach still reads survived instead of not_executed."
type: reference
category: reference
status: active
created: '2026-10-30'
last_updated: '2026-10-30'
components:
  - build_orchestration
  - testing_quality
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261023-test-breaker-no-op-alterations.md
---

# KI-BO-20261030-effect-check-cannot-judge-cli-driven-tests

> Filed 2026-10-30. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. No wrong verdict: the check abstains. But it abstains for most tests here.
- **Status:** open, no AC.
- **First seen:** 2026-10-29 · **Last seen:** 2026-10-30

## Background

As first built (5211dbe4e), the effect check traced only the pytest process. On ticket 05's gate
every test drives the writer and gate CLIs as child processes, so all 13 read `not_executed`
(blocking). fde974ed6 made the check abstain for a test that starts a child process; 82877f13b's
companion change in `_wvp_checks.py` does the same for check (d) on pins. Every gate since then
shows "run-or-not-run could not be traced for a child process the test started" on these rows.

## Fix direction (not decided)

Carry the trace into child Python processes (for example a `sitecustomize`-style hook enabled by
an environment variable, each child writing its lines under the current test's key), so the
effect check can judge CLI-driven tests too.
