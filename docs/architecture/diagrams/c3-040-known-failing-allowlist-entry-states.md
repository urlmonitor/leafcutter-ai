---
title: "Known-Failing Allowlist Entry — States"
description: "L3 state view of one entry in config/known_failing_tests.yaml as the known_failing_tests pytest plugin sees it during a run: read at session start, then rejected (a required field is absent or the expiry is not an ISO date), expired (its expiry date has passed), or tracked (it exempts its named failing test). A tracked entry whose test passes is now-passing. Rejected, expired and now-passing entries are flagged for removal and fail the run."
type: architecture
flight_level: L3-Component
diagram_type: state
status: draft
root: true
created: 2026-12-22
last_updated: 2026-12-22
source_ticket: null
components:
  - testing_quality
related_docs:
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d-1.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d-2.yaml
related_code:
  - scripts/ac_store/known_failing_tests.py
  - config/known_failing_tests.yaml
  - pytest.ini
tags:
  - known-failing-tests
  - allowlist
  - test-gate
  - TQ-100d-2
---

# Known-Failing Allowlist Entry — States

This page answers one question: **when does an entry in the known-failing allowlist stop
exempting its test, and when is it flagged for removal?**

**Status: built.** The allowlist is `config/known_failing_tests.yaml`. It is read by the
pytest plugin `scripts/ac_store/known_failing_tests.py`, which `pytest.ini` loads on every
run (`-p scripts.ac_store.known_failing_tests`). The option `--known-failing-allowlist`
points the plugin at another file. Each entry needs three fields: `test` (the exact pytest
node id), `ticket_ref` (the ticket that tracks the fix) and `expiry` (an ISO date).

The plugin keeps no record between runs. It reads and sorts every entry again at the start
of each run, using that day's calendar date. So "an entry moves from tracked to expired"
means: the first run after the expiry date sorts it as expired.

```mermaid
stateDiagram-v2
    state "Listed - entry in config/known_failing_tests.yaml, read at session start" as Listed
    state "Rejected - a required field is absent or not valid" as Rejected
    state "Expired - expiry date has passed" as Expired
    state "Tracked - valid, exempts its named failing test" as Tracked
    state "Now-passing - its test passed in this run" as NowPassing
    state "Flagged for removal - run fails, VIOLATION line printed" as Flagged

    [*] --> Listed
    Listed --> Rejected : no test id, ticket_ref or expiry absent or empty, or expiry not an ISO date
    Listed --> Expired : expiry date earlier than today
    Listed --> Tracked : all three fields present and expiry is today or later
    Tracked --> Tracked : named test fails in its call phase - reported as xfail, the run is not blocked
    Tracked --> NowPassing : named test passes in its call phase and has no failed report in this run
    Tracked --> Expired : next run starts after the expiry date
    Rejected --> Flagged : violation recorded at session start
    Expired --> Flagged : violation recorded at session start
    NowPassing --> Flagged : stale-exemption violation added at session finish
    Flagged --> [*] : maintainer removes the entry from the allowlist
    note right of Tracked : a setup or teardown error of the named test is never exempted. A test that is not run this run leaves the entry tracked
    note left of Expired : rejected and expired entries exempt nothing - their named test fails the run like any other test
```

See also: [TQ-100d-1 — a failing test on a valid, unexpired allowlist entry does not block the run](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d-1.yaml)
(the behaviour this diagram draws).

## When an entry stops exempting its test

| The entry is | Its named test, when it fails | Flagged? |
|---|---|---|
| Tracked | Reported as an expected failure (xfail, reason `known failing, ticket <ticket_ref>`). It does not fail the run | Only once the test passes |
| Rejected | Fails the run like any other test | Yes, from the first run that reads it |
| Expired | Fails the run like any other test | Yes, from the first run after the expiry date |
| Now-passing | (It passed) | Yes, at the end of that run |

An entry stops exempting its test at the start of the first run where it is rejected or
expired. It is flagged for removal in that same run. A tracked entry is flagged in the run
where its test passes.

## The states

| State | How the plugin decides | Where in `known_failing_tests.py` |
|---|---|---|
| Listed | One item of the `entries:` list, read once per session in `pytest_configure` | `pytest_configure`, `load_entries` |
| Rejected | The item is not a mapping or has no `test`; or `ticket_ref` or `expiry` is absent or empty; or `expiry` cannot be read as an ISO date (that counts as missing). The message names every missing field | `classify_entry` (`REQUIRED_FIELDS`, `parse_expiry`) |
| Expired | `expiry < today`. The expiry day itself is still valid | `classify_entry` |
| Tracked | All fields present and the expiry is today or later. The entry goes into the exempt set, keyed by the exact node id | `classify_entry`, `AllowlistState.__init__` |
| Now-passing | A tracked entry whose test had a passing call phase and no failed report (setup, call or teardown) in this run | `AllowlistState.stale_violations`, `pytest_runtest_logreport` |
| Flagged for removal | The entry's message is in the violation list. If the run would otherwise pass, its exit status becomes "tests failed". Every violation is printed as `KNOWN-FAILING ALLOWLIST VIOLATION: ...` in the `known-failing allowlist` section of the summary | `pytest_sessionfinish`, `pytest_terminal_summary` |

## The transitions

| From | To | Trigger | Code |
|---|---|---|---|
| (start) | Listed | The entry is written into the allowlist file, and a run reads it | `pytest_configure` |
| Listed | Rejected | A required field is absent: no `test`, `ticket_ref` or `expiry` empty or absent, or an expiry that is not an ISO date | `classify_entry` |
| Listed | Expired | The expiry date is earlier than the run's calendar date | `classify_entry` (`expiry < today`) |
| Listed | Tracked | All three fields are present and the expiry is today or later | `classify_entry` returns `valid` |
| Tracked | Tracked | The named test fails in its call phase. The report is turned into an xfail | `pytest_runtest_makereport` |
| Tracked | Now-passing | The named test passes in its call phase and never fails in this run | `pytest_runtest_logreport`, `stale_violations` |
| Tracked | Expired | The next run starts after the expiry date. No record is kept, so this is the next run sorting the entry again | `pytest_configure` (`datetime.date.today()`), `classify_entry` |
| Rejected, Expired | Flagged | Recorded as a violation when the allowlist is read | `AllowlistState.__init__` |
| Now-passing | Flagged | Added as a stale-exemption violation when the session finishes | `pytest_sessionfinish` |
| Flagged | (end) | A maintainer removes the entry. Until then every run that reads it fails | `pytest_sessionfinish` |

**Not drawn here.** These conditions concern the whole file, not one entry. A missing
default file is an empty allowlist. A missing file named with `--known-failing-allowlist`,
an unreadable file, malformed YAML, or a file without an `entries` list is logged at
WARNING and exempts nothing. These cases print a `KNOWN-FAILING ALLOWLIST WARNING` line and
do not fail the run by themselves. Under pytest-xdist, only the controller process sets
the exit status.

## Legend

| Element | Meaning |
|---|---|
| Rounded box | A state of one allowlist entry within a run. The text after the dash says what it means |
| Arrow with a label | What moves the entry to the next state, named by the mechanism in the plugin |
| Arrow from a state back to itself | The entry stays in that state |
| `[*]` at the start | The entry is written into the allowlist file |
| `[*]` at the end | The entry has been removed from the file |
| Note | A rule that applies to the state it is attached to |

## Cross-Links

- Plugin: `scripts/ac_store/known_failing_tests.py`
- Allowlist file: `config/known_failing_tests.yaml`
- Behaviour: [TQ-100d-1](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d-1.yaml)
- Parent requirement: [TQ-100d](../../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100d.yaml)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-22 [architecture-diagram-author, TQ-100d-2]: Initial creation.
  Numbered c3-040: scripts/next_diagram_seq.py 3 returned 39, but a
  parallel TQ-100b-3 diagram in the same workspace took c3-039 first;
  c3-040 was free on every remote branch on 2026-12-22. The frontmatter and Legend are
  written by hand under the scaffold-free pass dec-b10271ebb40b9eaa,
  because scripts/scaffold/new_arch_doc.py does not exist in this
  repository (see c3-031). root: true, as on c3-031: no L2 doc for
  testing_quality exists, and check-mermaid-parent-link refuses an L3
  parent for an L3 diagram. States and edges are taken from
  scripts/ac_store/known_failing_tests.py, not from the AC text. The
  plugin keeps no record between runs, so Tracked -> Expired is drawn as
  the next run sorting the entry again.
====================================================================
-->
