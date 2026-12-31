---
title: "KI-BO-20261222-a-halt-releases-the-whole-build-set — the fast lane builds, gates and commits a multi-AC build set as one unit, so any halt (one AC's wrong version, one hook) releases every claimed AC back to todo, including ACs mark_done has just set done, and commits none of them; pointing the lane at a root AC means one failure anywhere loses the whole run"
description: "medium — the build set is claimed once (fast-lane-ship.js:1204-1206), passed whole to one test-writer, one coder, one green gate, one wrong-version gate (work key = the target AC, --ac-ids = the whole set, :1749, :1761) and one commit (:1774-1800). Every halt after the claim calls releaseClaimed with the whole claimed list; the release CLI always passes done_ids=[] (fast_lane.py:601), so release_claim (_fl_lifecycle.py:381-425) resets every claimed AC to todo, done or not. Seen: wf_c25a29ad-7cc released TQ-700e-2, e-2-i and e-2-ii after mark_done had set all three done; wf_892d30ac-bff released a 4-AC set on one wrong-version halt."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260928-release-decline-reported-as-partial-success.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261009-one-halted-ticket-stops-the-whole-epic-run.md
---

# KI-BO-20261222-a-halt-releases-the-whole-build-set — the fast lane's build set is all or nothing

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. No wrong record is committed, and the work stays on disk in the workspace.
  But a set of N ACs gets no commit unless all N pass every gate together, and the AC records are
  reset to `todo`, so the operator must re-mark finished ACs by hand. In practice the lane can
  only be aimed at one small L2 at a time; aiming it at a root AC was not workable on TQ-700.
- **Status:** open, no AC. Most of this is by design (BO-2400f-10: release on every post-claim
  halt; "done_ids=[] resets even already-done claims", `fast-lane-ship.js:1827-1828`). Filed as a
  design constraint for the next lane version, not as a code bug.
- **Occurrences:** every multi-AC halt on the TQ-700 branch, 2026-12-21/22. Two that show it most
  plainly:
  - `wf_c25a29ad-7cc` (`TQ-700e-2`, 3 ACs): `mark_done` set all three `done`, the commit was refused
    by `check-folder-density`, and `release-on-commit-fail` returned
    `{"released": ["TQ-700e-2", "TQ-700e-2-i", "TQ-700e-2-ii"]}`.
  - `wf_892d30ac-bff` (`TQ-700g-1`, 4 ACs including the prerequisite `TQ-700e-1`): one halt at the
    wrong-version finish step returned `{"released": ["TQ-700e-1", "TQ-700g-1", "TQ-700g-1-i",
    "TQ-700g-1-ii"]}`.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`):
  - `templates/workflows-js/fast-lane-ship.js:1204-1206` — `claimedIdsCsv` and the one
    `releaseInvocation` for the whole claimed set.
  - `:519-528` — `releaseClaimed()`, used by every post-claim halt (`:1284`, `:1364`, `:1385`,
    `:1449`, `:1468`, `:1553`, `:1574`, `:1676`, `:1740`, `:1829`) and by `releaseOnDecline()`
    (`:724-727`).
  - `:1749`, `:1761` — the wrong-version `list` and `finish` run once for the whole set
    (`--work-key ${targetAc} --ac-ids ${batchIdsCsv}`); one unfinished name anywhere fails the
    gate for every AC.
  - `:1770-1800` — one `mark_done` for the whole set, then one commit.
  - `scripts/build_orchestration/fast_lane.py:598-602` — `release` calls
    `release_claim(ac_ids, [], ...)`: `done_ids` is always empty.
  - `scripts/build_orchestration/_fl_lifecycle.py:381-425` — `release_claim()` writes `todo` to every
    id not in `done_ids`, whatever its current status.
  - `scripts/build_orchestration/fast_lane.py:235-266` — the set never contains an AC that was
    already `done` before the run (`exclude_done=True`; done prerequisites are skipped), so ACs
    finished in an earlier run are not touched.

## What the code confirms

- **Already done before the run:** not in the build set, never claimed, never released.
- **Built in this run, halted before commit:** every claimed AC goes back to `todo`, whichever AC
  caused the halt. No partial commit exists to keep.
- **Built in this run, `mark_done` succeeded, commit failed:** every claimed AC is rolled from `done`
  back to `todo` (`Roll` verb, `:1829-1832`), because nothing was committed.
- **Not confirmed here:** what a re-run aimed at the same root does with the uncommitted files the
  halted run left in an existing workspace. The re-run resolves the same set (all `todo` again) and
  starts again at the test writer; whether that writer and coder reuse or overwrite the files on
  disk was not traced.

## Detection

A halt whose `released_ac_ids` lists ACs other than the one the halt detail names, or a commit-phase
halt after `mark_done` reported `all_done: true`.

## Workaround

Aim the lane at one L2 (or a leaf) at a time. After a halt, finish by hand: run the gates, set the
finished ACs back to `done`, commit.

## Fix direction (not decided)

Make the unit of commit smaller than the build set: build in dependency order and commit each AC
(or each L2 with its children) as soon as its own gates pass, so a later halt releases only what is
not yet committed. That needs the wrong-version gate run per AC (or per L2) rather than once for
the whole set, and `release` to receive the ids that were committed as `done_ids`. Size ratchet:
see `KI-BO-20260930-fast-lane-ship-is-649-lines-over-and-cannot-grow`.

**Pattern:** a batch that is claimed, gated and committed as one transaction, so its failure
granularity is the whole batch even when its members are independent.
