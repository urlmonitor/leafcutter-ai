---
title: "KI-ACS-20261214-done-proof-cannot-prove-an-ac-with-a-live-integration-test — mark_ac_done --test-root runs every linked test file in one pytest session, so an AC proven by a unit test plus a live integration test is refused both without the live opt-in (skipped is not PASSED) and with it (the consumer's guard refuses the mixed session, returncode 4)"
description: "medium — done_proof._run_pytest_and_parse (:1262-1390) builds one pytest command over all linked files (:1360-1361) and adds selection arguments only for _MANUAL tests. Only PASSED counts (:1508). A live test is skipped unless the consumer's opt-in is set. A consumer that requires live tests to run in a session of their own fails the whole run with returncode 4, which the proof reports as 'pytest run unfinished' (:1386-1389). No call proves such an AC. DIAGraph marked INF-121c-1 done by hand on 2026-12-14."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - ac_store
related_docs:
  - docs/known-issues/ac-store.md
  - docs/known-issues/README.md
  - docs/known-issues/ac-store/open-low-ki-acs-20261013-done-proof-cannot-see-manual-tests.md
---

# KI-ACS-20261214-done-proof-cannot-prove-an-ac-with-a-live-integration-test — one pytest session for every linked file

> Index: [ac-store.md](../ac-store.md).
> Filename severity is the three-level index bucket (`low`); the
> original grading is the `**Severity:**` line below.

- **Severity:** medium. No call of `mark_ac_done.py --test-root` can prove the AC, so the
  done-proof gate is bypassed by a hand edit of `work_status`. That is exactly the edit the gate
  exists to prevent. Nothing wrong is marked done by the tool itself.
- **Status:** open, no AC.
- **Occurrences:** 2 (DIAGraph: INF-120a-1 and INF-120c-2, November 2026, refused as skipped;
  INF-121c-1 and INF-121c-2, 2026-12-14). · **First seen:** 2026-11 · **Last seen:** 2026-12-14
- **Where:** `scripts/ac_store/done_proof.py` `_run_pytest_and_parse` (`:1262-1390`; the
  command at `:1360-1361`, the unfinished-run sentinel at `:1386-1389`), the PASSED-only rule
  (`:1508`). `scripts/ac_store/_done_proof_phase_helpers.py` `_manual_opt_in_args` (`:621`).
  `scripts/ac_store/mark_ac_done.py` `mark_ac_done` (the gate call) and `_composite_verdict`
  (`:96-150`). Deployed under `.leafcutter/scripts/ac_store/` with the same line numbers.
  Verified on origin/main `3324a5d54`.

## Mechanism

1. `verify_done_eligible` collects every test file linked to the AC by a `# covers:` tag and
   hands them to `_run_pytest_and_parse` together. It builds one command,
   `python -m pytest -v --tb=no --no-header <manual opt-in args> <file> <file> ...`, and runs it
   once (`:1360-1372`).
2. The only selection the proof adds is `_manual_opt_in_args`, which covers `_MANUAL` tests
   (the KI-ACS-20261013 fix). There is nothing comparable for a consumer's live or integration
   tests. The proof has no way to set the consumer's opt-in or to pick a marker.
3. Without the opt-in, a consumer's live test is reported `SKIPPED`. Only `PASSED` counts
   (`:1508`), so the AC is refused: `linked test skipped: <nodeid>`.
4. With the opt-in, a consumer may refuse a session that mixes live and non-live tests, which is
   a reasonable safety rule for tests that write to a shared store. DIAGraph's session guard
   raises `pytest.UsageError` ("runs integration tests only, but this selection holds N test(s)
   that are not integration tests ... Select with -m integration"). pytest exits 4. The proof
   reads any returncode other than 0 or 1 as an unfinished run (`:1386-1389`), and the AC is
   refused again.
5. So an AC whose proof is a unit test plus a live test has no passing call. Each half on its
   own would pass. Only the single combined session fails.
6. For a composite, `mark_ac_done` without `--test-root` collects no covers tags
   (`_composite_verdict`, `:125`). Every child counts as unproven, and the AC goes to
   `in_progress`, not `done`. So leaving out `--test-root` does not help either.

## Seen (DIAGraph)

Without the opt-in:

```
REFUSED: INF-121c-2 is not eligible for done — linked test skipped: tests/integration/test_inf_121c_2.py::test_live_kind_change_leaves_exactly_one_catalogue_kind
exit: 3
```

INF-120a-1 and INF-120c-2 were refused the same way in November.

With the opt-in, twice on 2026-12-14 (11:13Z and 13:45Z):

```
$ DIAGRAPH_TEST_ALLOW_LIVE=1 DIAGRAPH_TEST_ALLOW_LIVE_WRITES=1 python .leafcutter/scripts/ac_store/mark_ac_done.py --ac INF-121c-1 --test-root tests
WARNING: done_proof: pytest run unfinished: 2 file(s), returncode 4
REFUSED: INF-121c-1 is not eligible for done — could not verify INF-121c-1: the run did not finish -- pytest run unfinished: 2 file(s), returncode 4
exit: 3
```

The two linked files were run separately by hand. The live test passed (1 passed, 843.9 s) and
the unit file passed (4 passed). INF-121c-1 was then marked done by a hand edit.

## Fix direction

- Run the linked files in groups the consumer can define, not in one session. The smallest
  change is one pytest run per linked file, merging the outcome maps. A cheaper option is to
  group by a consumer-declared marker: `skills_config.json` names the live marker and its opt-in
  variables, and the proof runs `-m <marker>` with the opt-in set and `-m "not <marker>"`
  without it.
- Keep the PASSED-only rule. A skipped live test is not proof. But make the refusal say how to
  get proof ("linked test is a live test: set <variables>"), so the caller does not have to guess.
- Make the timeout budget per group. A live test can take many minutes (843.9 s here), which
  says nothing about a hang in the unit file.

**Related.** KI-ACS-20261013 (the done proof could not see `_MANUAL` tests). Ticket 19 handled
that in code with `_manual_opt_in_args`, an opt-in for that one category. This entry is the same
gap for a consumer's live tests.
