---
title: "KI-TQ-20261224-docs-only-guard-list-misses-tests-that-read-docs — CI skips tests that read the known-issue register or the AC store on a docs-only pull request, so it goes green and breaks main"
description: "high — a pull request that changes only data files runs the fixed guard_tests list of scripts/ci/data_only_changes.json instead of the eight test shards. Tests that read the same files but are not on the list are not run. #1600 and #1617 merged green on 2026-12-24 and each turned main and every open pull request red."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - testing_quality
related_docs:
  - docs/known-issues/testing-quality.md
---

# KI-TQ-20261224-docs-only-guard-list-misses-tests-that-read-docs — CI skips tests that read the known-issue register or the AC store on a docs-only pull request, so it goes green and breaks main

> Filed 2026-12-24. Index: [testing-quality.md](../testing-quality.md).

- **Severity:** high. A green pull request breaks main, and every open pull request is red until
  someone repairs it.
- **Status:** open, no AC.
- **Occurrences:** 2, both on 2026-12-24:
  - PR #1600 (84 AC records set to done, five given a `test_rationale`) broke the untagged-done ratchet. Repaired by #1608.
  - PR #1617 (the count line of `testing-quality.md`) broke four tests. Repaired by #1620.
- **First seen:** 2026-12-24 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `45068469d`): `scripts/ci/data_only_changes.json`, `guard_tests`; job
  `data-guards` in `.github/workflows/ci.yml`.

## Symptom

The pull request passes every required check. After the merge, the full suite fails on main and on
each open pull request, in tests that the pull request never ran.

## Mechanism

A pull request is data-only when all its files are data files, for example under
`docs/known-issues/` or `docs/acceptance-criteria/`. Its test shards are skipped, and the job
`data-guards` runs the tests named in `guard_tests`, plus the tests that cover a changed AC. The
list is kept by hand. On 2026-12-24 it held no test that reads the known-issue register. For the
untagged-done count it held the test that the count does not grow, but not the one that failed
when the count fell below `HIGH_WATER_MARK`.

The four tests that #1617 broke compare the register's count line with its folder
(`register_counts_match_the_directory()` in `unit_tests/evals/tq200d2/_probes.py`).

## Detection

Main turns red right after a pull request whose shards were skipped, and the failing test reads a
file that this pull request changed.

## Workaround

Before merging a data-only pull request, search `unit_tests` for the changed file or folder and
run what reads it. For `testing-quality.md`: the `test_tq200d*docs*.py` files under
`unit_tests/evals/`, about two minutes.

## Fix direction (not decided)

1. Add the missing tests to `guard_tests`: those that call `register_counts_match_the_directory()`
   and, for #1600,
   `test_waived_close_does_not_raise_the_count_and_an_unwaived_close_still_fails_the_ratchet`.
2. So the list cannot fall behind again: a test that fails when a test reads a real file under one
   of the `data_roots` and is neither on the list nor excused with a reason.
