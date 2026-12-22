---
title: "KI-TQ-20261222-allowlist-entry-for-a-test-that-never-runs-is-never-flagged — a known-failing entry whose test is renamed, removed or deselected stays silently tracked until it expires"
description: "medium — the known-failing allowlist flags an entry as stale only when its test passed in the run; an entry naming a test that never ran (renamed, deleted, deselected) is neither exempting nor flagged, so it sits in the list until its expiry date"
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - testing_quality
related_docs:
  - docs/known-issues/testing-quality.md
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d-1.yaml
  - docs/architecture/diagrams/c3-040-known-failing-allowlist-entry-states.md
---

# KI-TQ-20261222-allowlist-entry-for-a-test-that-never-runs-is-never-flagged — a known-failing entry whose test is renamed, removed or deselected stays silently tracked until it expires

> Filed 2026-12-22. Index: [testing-quality.md](../testing-quality.md).

- **Severity:** medium. The allowlist's anti-rot promise (TQ-100d: the list cannot quietly rot) does not hold for entries whose test no longer exists.
- **Status:** open, no AC. Found while drawing the TQ-100d-2 allowlist state diagram.
- **Occurrences:** 1 (code reading, 2026-12-22).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `scripts/ac_store/known_failing_tests.py` (`pytest_runtest_logreport`, `pytest_sessionfinish`, `stale_violations`).

## Symptom

An entry in `config/known_failing_tests.yaml` names a node id that is renamed, deleted or deselected. The run passes and prints no allowlist violation. The entry stays in the file, apparently tracking a failure, until its expiry date passes.

## Mechanism

`pytest_runtest_logreport` records only node ids that failed or passed in their call phase. `stale_violations()` flags an entry when its test is in the passed set and not in the failed set. A test that never produced a report is in neither set, so its entry is not flagged. Matching is by exact node id, so a rename is enough.

## Fix direction

At session finish, flag a valid entry whose node id was not collected in the run, at least for a full (unselected) run. Decide how a deliberately partial run (`-k`, a single file, xdist sharding) avoids false flags, for example by checking collection only when the entry's file was collected.
