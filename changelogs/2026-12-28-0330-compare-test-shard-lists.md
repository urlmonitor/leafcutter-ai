---
title: "A pull request goes red when its test shards collected different lists"
date: "2026-12-28"
time: "03:30"
type: manual
components:
  - testing_quality
summary: "If the eight test machines do not split the same list of tests, the pull request now fails instead of silently leaving tests out."
description: "Each test shard uploads a fingerprint of the list it collected, and the aggregate check compares all of them."
breaking: false
---

## Entry

Each of the eight test shards collects the whole suite and runs its part. Nothing checked that all of them saw the same list, so a test could run on no machine, or on two, with every shard green.

Each shard now uploads the number of tests it collected and a fingerprint of their ids that does not depend on their order. The `Test suite (pytest)` check compares all eight and fails, naming the shards, when they differ or when one is missing. If the lists differ, re-run all jobs: re-running only the failed ones compares the same fingerprints again. If a fingerprint is only missing, re-running the failed jobs uploads it.

A race in a test helper is fixed too: threads that asked for the throwaway RSA keys at the same moment could each generate their own, which made one post-merge follow-up test fail when it ran alone.
