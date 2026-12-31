---
title: "KI-BO-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files — the gate's finish step is declined by the auto-mode permission classifier when a subagent runs it, and its consumer sweep times out on a test file that takes longer than its 330 s budget"
description: "high — on EPIC-OnceANamedWrongVersionIsPreparedAnd the build-feature drive halted at 'Wrong-version finish step did not pass: null' on tickets 05 and 08 because the command-step-runner's Bash call was declined ('[Security Test Removal]'); the same command run from the main loop was allowed. Separately, after TQ-500g-1-xiii's pin checks, test_tq_500g_1_xi.py takes 423 s, so the consumer sweep (330 s per file) reads it 'inconclusive' and stops every gate that edits it."
type: reference
category: reference
status: active
created: '2026-10-30'
last_updated: '2026-12-23'
components:
  - build_orchestration
  - testing_quality
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/reference/wrong-version-pins.md
---

# KI-BO-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files

> Filed 2026-10-30. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high. Each stops a drive after every phase is done; neither is a wrong verdict.
- **Status:** open, no AC.
- **First seen:** 2026-10-26 · **Last seen:** 2026-12-23 (symptom 2, fast lane)

## Symptom 1: the finish step is declined under auto mode

The drive's `bf-wv-finish` step (command-step-runner) answered `{"declined": true, "reason": "The
Claude Code permission classifier denied the Bash call with the reason \"[Security Test
Removal]\""}` on ticket 05 (run `wf_91d5ae76-22f`) and ticket 08 (run `wf_e2b000d0-c09`). The
route reads that as `null` and halts: "Wrong-version finish step did not pass: null". The same
`wrong_version_gate.py finish` command, run from the main session with the drive's own
test-breaker reply, was allowed every time (tickets 03, 05, 06, 07, 08).

The halt message does not say the step was declined; the reason is only in the journal.

**Fast lane, 2026-12-21/22 (TQ-700).** Two more, in the fast lane's `wv-finish` step: run
`wf_72810b4a-630` (`TQ-700e-1`) and run `wf_232a6b74-a38` (`TQ-700d-1`). Each journal shows the
command-step-runner's reply naming the permission classifier's denial with "Security Test
Removal". Both were finished by hand (commits `4c135ff2e`, `ff147ebb8` on `ac/tq-700-run-tests`).
The same TQ-700 build also hit the runner's own declines and an unreadable test-breaker reply;
those are recorded in
[KI-BO-20261104](open-high-ki-bo-20261104-wrong-version-finish-fails-in-the-command-runner.md).

## Symptom 2: the consumer sweep times out on a slow edited test file

The sweep re-runs every existing test file the work edited, with the done-proof pytest budget
(330 s). After TQ-500g-1-xiii, every `list`/`finish` re-checks each pin (a child interpreter per
Python file and one traced pytest run), and `unit_tests/build_orchestration/test_tq_500g_1_xi.py`
went from 70 s to 423 s. Ticket 05's gate stopped twice with `reason: inconclusive` ("pytest
exceeded its 330.0s timeout budget"). It passed with `LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS=1200`.

**Fast lane, 2026-12-23 (DK-700f-5 / DK-700d-3-ii, Windows).** The sweep's base run of one slow
integration test file (6 tests, about 235-330 s on this machine) ended `inconclusive`, and the
gate failed at the sweep. The budget is still the done-proof one: the sweep's base and
working-tree sides go through `_wvr_pytest.run_selected` (`scripts/build_orchestration/_cs_runs.py:162-168`),
whose budget is `done_proof._resolve_pytest_timeout_seconds` (`_wvr_pytest.py:238`): 30 s plus
300 s per file (`scripts/ac_store/done_proof.py:278-279`), so 330 s for one file. A run near the
budget passes or stops depending on machine load. **Not verified:** which file it was; the
6-test count matches `unit_tests/standalone_agent/test_dk_700d_3_ii_recorded_claude_boundary.py`.
A new file is swept only if the sweep counts it as existing, which
`KI-TQ-20261223-sweep-at-head-counts-the-work-s-own-committed-tests-as-existing` explains when
the tests were committed earlier in the same work; that link is also not verified.

## Fix direction (not decided)

- Report a declined step as declined (with the classifier's reason), not as `null`.
- Give the sweep its own budget, or make the pin checks cheaper in test sandboxes, or split
  `test_tq_500g_1_xi.py`.
