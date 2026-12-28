---
title: "The slowest CI test shard finishes sooner"
date: "2026-12-27"
time: "23:00"
type: manual
components:
  - testing_quality
summary: "A pull request's test result arrives sooner: in the first CI run the slowest test shard took 40 minutes instead of 57."
description: "The test-shard job keeps each test module whole and gives the heaviest modules out first. The recorded test durations are unchanged."
breaking: false
---

## Entry

The eight test shard jobs of a pull request took between 14 and 57 minutes, setup included. They were cut as consecutive blocks of the collected tests, from a durations file that lacked half of today's tests, so new tests landed together.

`scripts/ci/whole_module_split.py` now keeps each test module in one shard and places the heaviest modules first, each in the shard with the least time so far. A test without a recorded duration counts as the average one. Every test still runs exactly once, and the number of shards is unchanged.

`.github/test_durations.json` is unchanged. It was last measured on 2026-10-07 and lacks about half of today's tests, so the shards are still uneven: in the first CI run the jobs took between 21 and 40 minutes. Three test files that left modules removed or replaced for later tests were also repaired.
