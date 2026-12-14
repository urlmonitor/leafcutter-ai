---
title: "KI-BO-20261030-pinning-epic-review-followups — seven medium findings from the combined pr-reviewer pass over EPIC-OnceANamedWrongVersionIsPreparedAnd, none blocking"
description: "low — the combined review of origin/main...HEAD (13 commits) found no high-confidence defect. Its seven mediums: pin check (d) and the runner judge 'not reached' differently; check (d) runs without the database plugin; fixture lines go to the first test only; the child-process exemption is too broad and incomplete; a stale plan gives a misleading reason; a malformed pin is never replaced or reset; a declaration on 'the fix undone' is silently ignored."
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
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261030-effect-check-cannot-judge-cli-driven-tests.md
  - docs/reference/wrong-version-pins.md
---

# KI-BO-20261030-pinning-epic-review-followups

> Filed 2026-10-30. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium each, by the reviewer; none was reproduced, so none is confirmed.
- **Status:** open, no AC. Source: the pr-reviewer pass over the whole epic diff, 2026-10-30.

| # | Where | Finding |
|---|---|---|
| M-1 | `_wvp_checks._judge_reach` vs `_wvr_trace.apply_reach` | Check (d) fails a pin only when no holder reaches a changed line; the runner marks each non-reaching holder `not_executed` (blocking). With two holders of which one never reaches the line, (d) passes the pin and the gate still blocks. Either (d) judges per holder, or the reference page says so. |
| M-2 | `_wvp_checks._effect_check` | The traced run passes no database plugin (the runner's baseline does). A `requires_db` holder fails or skips before reaching its code and reads "not reached", sending a good pin back to the preparer and refusing a declared replacement outright. |
| M-3 | `_wvr_trace_plugin.pytest_runtest_protocol` | Lines run by a module- or session-scoped fixture are recorded under the first test that requests it; later tests that depend on it can read `not_executed`. |
| M-4 | `_wvr_trace_plugin._watch_spawns` | Any `Popen` (even a fixture's `git status`) exempts the test from the effect check; a spawn outside any test exempts every test. `os.fork`, `multiprocessing`, `os.exec*` and asyncio subprocesses are not watched. `_wvr_trace._read` uses a private helper of `done_proof_kind_support`. |
| M-5 | `_wvw_write._build`, `_wvp_plan.plan_for_write` | When the plan is recomputed at write time, `sent` still comes from the stale record, so a name that became to-prepare gets an empty answer and a misleading reason (fails closed). |
| M-6 | `_wvp_store._candidate`, `reset` | A stored entry that is neither usable nor a reset marker blocks pinning that name for good, and `reset` clears only usable pins, so it cannot clear it. |
| M-7 | `_wvr_scope.owed_names` | A `declared_replacements` key for "the fix undone" passes the AC validator and is then silently ignored. |

Low items the reviewer also listed: stale "TWIN" comments above the now-shared marker pairs in
build-feature.js and build-ticket.js; reformatting churn in fast-lane-ship.js; the runner prepares
each wrong version twice (`_trace_scope` and `_files_for`); the c3-035 diagram does not show the new
modules.
