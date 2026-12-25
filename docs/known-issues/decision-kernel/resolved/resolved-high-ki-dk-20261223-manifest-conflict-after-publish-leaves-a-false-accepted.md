---
title: "KI-DK-20261223-manifest-conflict-after-publish-leaves-a-false-accepted — when a reused output_dir already holds a different repair-manifest.json, the BA lint loop publishes the batch and then raises, and the next run with the same evidence reports accepted without replaying"
description: "high — in kernel/standalone_agent/ba_lint/ba_lint_loop.py the round is written as accepted (on_validated, :183) and the batch published (graph/factory.py:272-274) before _publish_manifest runs (:189-190, :194-197). output.write_manifest keeps identical content but links with exclusive creation (output.py:65-74), so a different repair-manifest.json already in output_dir makes it raise OutputRejectedError after the batch is out. A later run loads the accepted round, sees a manifest present (:259), skips the replay and returns LoopRun('accepted') (:261-269) although the manifest belongs to another run. DK-700f-5 review follow-up M-2, verified by reading the code."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-24'
components:
  - decision_kernel
related_docs:
  - docs/known-issues/decision-kernel.md
  - docs/architecture/components/decision-kernel.md
  - docs/known-issues/decision-kernel/resolved/resolved-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md
---

# KI-DK-20261223-manifest-conflict-after-publish-leaves-a-false-accepted — publish, then raise, then a false "accepted"

> Filed 2026-12-23. Index: [decision-kernel.md](../../decision-kernel.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high (silent wrong behaviour). The first run raises, which is loud. But it raises
  after the batch is already published, and the next run reports `accepted` for an output
  directory whose repair manifest is not the one for that batch. The manifest's presence is the
  loop's own "publication complete" marker, so the false state is invisible to the loop.
- **Status:** **RESOLVED 2026-12-24** by `DK-700f-5-v` (commit `d3257b1ab`): `_run_round` refuses a `repair-manifest.json` already present before a round, and a resumed run accepts a present manifest only when its `repairs` equal the accepted round's. Verified by `unit_tests/standalone_agent/dk_700f_5/test_dk_700f_5_v_foreign_manifest.py`, red without the fix and green with it under `AC_ENFORCE_STRICT=1`. Originally review follow-up **M-2** of `DK-700f-5` (PR #1583).
- **Occurrences:** 0 observed in a live run. Found in review and verified by reading the code.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `6130ee68f`):
  - `kernel/standalone_agent/graph/factory.py:270-274`: `stages.validate()`, then the caller's
    `on_validated()`, then `stages.publish()`, the batch write.
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:183`: `on_validated` writes the round
    record, whose disposition `lint_batch` set to `accepted` (`:149`).
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:179-190`: the `try` (`:179-188`) covers only `graph.run`;
    `_publish_manifest` (`:189-190`) runs after it, so its failure does not mark the round
    rejected.
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:194-197` and
    `kernel/standalone_agent/output.py:65-74`, `write_manifest`: if a file with that name exists
    and differs, `os.link` fails and `fail_output_rejected("Manifest publication failed: ...")`
    raises.
  - `kernel/standalone_agent/ba_lint/ba_lint_loop.py:256-269`, `run_ba_lint_loop`: on a later run
    with the same evidence directory, the last round is `accepted` and `repair-manifest.json`
    exists, so `_replay` is skipped; the loop condition is false for an accepted round, and the
    run returns `LoopRun("accepted", rounds)`.

## Sequence

1. Run A, with an `output_dir` that already holds a `repair-manifest.json` from another run:
   validation passes, the round is stored `accepted`, the batch is published, then the manifest
   write raises `OutputRejectedError`.
2. Run B, same evidence directory and output directory: the loaded rounds end in `accepted`, a
   manifest is present, so nothing is replayed and nothing is checked; B answers `accepted`.

## Detection

Compare `repair-manifest.json` in the output directory with the `repairs` of the last accepted
round in the evidence directory. A difference, after a run that raised "Manifest publication
failed", is this issue.

## Fix direction (not decided)

- Check that the manifest can be written (absent, or identical) before publishing the batch, and
  refuse up front otherwise.
- Or mark the round rejected when `_publish_manifest` fails, as `_run_round` already does for a
  refused `graph.run`.
- On resume, treat a present manifest as complete only when its content matches the accepted
  round's repairs.
