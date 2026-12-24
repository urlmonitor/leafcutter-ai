---
title: "KI-TQ-20261224-probe-only-listener-can-accept-a-second-connection — the stand-in database of the live-lane tests can let a second connection through before it closes, so a test that needs that connection refused fails now and then"
description: "low — Listener in unit_tests/suite_performance/_live_lane_harness.py, mode probe_only, closes its socket only after accept() has returned in its own thread. A client that connects before that lands in the listen queue and is connected. test_tq_600a_13_xxii failed this way in CI on 2026-12-24 (PR #1608, shard 7/8) and passed on PR #1606 with the same main."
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

# KI-TQ-20261224-probe-only-listener-can-accept-a-second-connection — the stand-in database of the live-lane tests can let a second connection through before it closes, so a test that needs that connection refused fails now and then

> Filed 2026-12-24. Index: [testing-quality.md](../testing-quality.md).

- **Severity:** low. It fails a sound pull request now and then; it never passes a bad one.
- **Status:** open, no AC.
- **Occurrences:** 1 on 2026-12-24, CI, PR #1608, "Test suite shard 7/8".
- **First seen:** 2026-12-24 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `9fee9977b`): `unit_tests/suite_performance/_live_lane_harness.py`,
  `Listener._serve`, mode `probe_only`. Seen in `test_tq_600a_13_xxii.py`,
  `test_tq_600a_13_xxii_a_database_that_answers_its_probe_then_refuses_the_first_connection_is_startup`.

## Symptom

`AssertionError: False is not True : a database that resets later connections is not reachable`.
The pull request changed one constant and its comment in another test file. The same shard had
passed on PR #1606, which has the same `origin/main` commit merged in.

## Mechanism

The listener listens with a queue of 8. Its thread accepts the first connection and then closes
the listening socket. Between the two, the kernel still completes new connections into the queue.
A second client that connects in that gap sees a working connection and is reset only later, so
the reachability check rightly reports the address as reachable. Found by reading the code; the
gap was not reproduced on purpose.

## Detection

This assertion fails while the change under test does not touch `scripts/ci/` or the harness, and
a rerun of the shard passes.

## Workaround

Rerun the failed shard.

## Fix direction (not decided)

Make the refusal certain instead of likely: have the harness close the listening socket before the
first connection is answered as healthy, or let the check make its second connection only after the
harness reports that the socket is closed.
