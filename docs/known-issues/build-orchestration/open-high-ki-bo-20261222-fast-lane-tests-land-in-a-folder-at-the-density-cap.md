---
title: "KI-BO-20261222-fast-lane-tests-land-in-a-folder-at-the-density-cap — the test design sends a deployed-step test to unit_tests/scripts/, which is at the 15-file folder-density cap, test-writer must write it there, and nothing checks the folder before the commit hook refuses it"
description: "high — design_prepass.py offers <test-root>/<parent dir name> of every declared file as a test directory (:140-143), so a record that declares scripts/build_phases_ac_store.py gets unit_tests/scripts/; test-designer must pick target_dir from that list (test-designer.md:119-123) and test-writer must write exactly there (test-writer.md:319-325). unit_tests/scripts/ was at 15 non-markdown files on the TQ-700 branch, so check-folder-density refused the lane's commit (check_folder_density.py:299-303) on 4 runs after every gate had passed and mark_done had run, and the lane rolled every AC back to todo. 11 TQ-700 commits record moving the file to unit_tests/ac_store/ by hand."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-30'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/testing-quality/open-low-ki-tq-20261030-test-designer-trap-fixture-has-no-reference-test.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261222-a-halt-releases-the-whole-build-set.md
---

# KI-BO-20261222-fast-lane-tests-land-in-a-folder-at-the-density-cap — a designed test directory that is full stops the fast lane at its commit

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high. The halt comes at the last step, after the tests, the code, review, the
  changelog and the wrong-version gate have all passed and `mark_done` has run. The lane then rolls
  every claimed AC back to `todo` and opens no PR. Nothing wrong is committed.
- **Status:** open. `DK-900b-1-x` covers build runs, which will not start then. No AC for the fast
  lane or for the pre-pass that offers full folders.
- **Occurrences:** 4 lane commits refused, all on branch `ac/tq-700-run-tests` (PR #1528),
  2026-12-21/22:
  - `wf_89ad81b5-ea8` (`TQ-700a-1`): `test_tq_700a_1_deployed.py`; finished by hand in `fb1a99f13`.
  - `wf_c25a29ad-7cc` (`TQ-700e-2`): `test_tq_700e_2_deployed.py`; by hand in `6c398ab37`.
  - `wf_59404654-fe7` (`TQ-700e-4`): `test_tq_700e_4_deployed_step.py`; by hand in `8ce800bc8`.
  - `wf_84d8932c-83d` (`TQ-700b-3`): `test_tq_700b_3_deployed_step.py`; by hand in `c549ddd65`.

  Seven more TQ-700 runs halted earlier for other reasons, and their recovery commits also record
  "written to unit_tests/scripts/, which is at its folder-density limit, so it lives in
  unit_tests/ac_store/" (`TQ-700d-3` `d52753a04`, `d-2` `363f08b65`, `a-4` `eba9935cc`, `a-3`
  `704512865`, `a-2` `5b7b81cfa`, `e-3` `90f158443`, `d-1` `ff147ebb8`). Those runs would have
  hit this at commit.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-30
- **Where** (at `origin/main` `5a3a0429c`):
  - `scripts/ac_store/design_prepass.py:131-144` — `named_test_dirs()`: the pre-pass `test_dirs`
    are the existing `test_spec` target_dirs plus `<test-root>/<parent dir name>` for every
    declared file (:140-143). A declared `scripts/build_phases_ac_store.py` (parent `scripts`)
    yields `unit_tests/scripts`. Each entry carries only `path` and `exists`.
  - `templates/agents/test-designer.md:119-123` — take `target_dir` from the pre-pass `test_dirs`,
    "never re-derive these facts".
  - `templates/agents/test-writer.md:319-325` — write each test "in the directory the entry's
    `target_dir` names"; never edit an entry of the design.
  - `templates/scripts/commit_guardian/check_folder_density.py:296-303` — a folder that goes from
    at most 15 to more than 15 non-markdown files is a violation; a folder already over 15 is
    only a warning.
  - `templates/workflows-js/fast-lane-ship.js:1770-1800` (commit phase: `mark_done`, then the
    commit) and `:1826-1832` (on a failed commit, roll every claim back to `todo`).

## Occurrence 2026-12-23 (DK-700f-5): new code modules too, not only tests

Fast-lane run `DK-700f-5` (merged as PR #1583, `897075e09`), Windows. `check-folder-density`
refused the lane's commit for two folders, at 17 and 21 files against the limit of 15, and a
restructuring pass had to move the new files into sub-folders before the commit went through.
The merged commit has them in `kernel/standalone_agent/ba_lint/` (3 modules and `__init__.py`)
and `unit_tests/standalone_agent/dk_700f_5/` (7 files and `__init__.py`).

This widens the entry beyond test directories. The records named flat paths for the **code**
as well: at authoring (`79fb5c70e`, PR #1541) `DK-700f-5.yaml` declared
`kernel/standalone_agent/ba_lint_loop.py` and `DK-700f-5-i.yaml` declared
`kernel/standalone_agent/ac_snapshot.py` (`declared_files`, `state: to_be_created`), and every
`test_spec` of the set had `target_dir: unit_tests/standalone_agent/`. Just before the merge both
`kernel/standalone_agent/` and `unit_tests/standalone_agent/` held exactly 15 non-markdown files
(counted at `897075e09^1`), so any new file in either was refused. Nothing in the technical
planner's `declared_files`, the test design or the lane plans a sub-folder for a set of new
modules up front. **Not verified:** which of the two folders was at 17 and which at 21.

## Occurrence 2026-12-30: four build runs

Build runs meet the same limit. The drafts of `gr-build-05292260`, `-22004979`, `-75970005` and
`-81779219` were put to the check at the commit each run started from: the new test file was the 16th
in `tests/kernel/integration/planning_run/`, `tests/kernel/integration/` or
`unit_tests/standalone_agent/`. When the designs were written, the folder was already full for two of
the four; for the other two it filled up before the build. So a hint in the pre-pass (fix direction 1)
helps, and a check at the start of a build is needed as well.

## Symptom

The commit agent reports `hook_failed` on "Check Folder Density (GE-120h-3)": "unit_tests/scripts/
now holds 16 non-markdown files against a limit of 15. The new file
unit_tests/scripts/test_tq_700e_4_deployed_step.py pushes it over", with `remedy null`. The lane
halts at `failing_phase: commit`, and `release-on-commit-fail` returns every built AC as released,
for example `{"released": ["TQ-700e-2", "TQ-700e-2-i", "TQ-700e-2-ii"]}` in `wf_c25a29ad-7cc`.

Upstream, the AC records name that folder: for example the last `test_spec` entry of
`TQ-700b-1.yaml` (`test_deployed_step_compares_two_runs_and_prints_one_comparison_answer`) has
`target_dir: unit_tests/scripts/`, and the record declares `scripts/build_phases_ac_store.py`.
27 TQ-700 records on the branch carry at least one such entry.

## Mechanism

1. The pre-pass derives a test directory from a declared file's parent directory name, with no
   reading of how full that directory is.
2. The test designer must choose from that list and has no field that tells it a directory is
   at the cap. A deploy-map record (one that declares `scripts/build_phases_ac_store.py`) gets
   `unit_tests/scripts/` as a candidate, and the designer used it for the deployed-step test.
3. The test writer is forbidden to change the design, so it writes the file into the full folder.
4. Nothing in the lane counts files per folder before the commit. The density hook is the first
   reader, at the end of the run. Its refusal names no remedy, so the commit agent stops.
5. Moving the file to `unit_tests/ac_store/` passes, because that folder was already over the cap
   and the hook only warns for it (:300-301). The working fix therefore makes an already over-full
   folder fuller.

**Lane KI or test-designer KI: both, filed as one entry.** The test designer half (point 1 and 2)
also affects `/build-feature`, and it is not a test-writer defect, since the test writer is told to
follow the design exactly. The lane half (point 4) is that a cheap, deterministic check runs only
at the very end. One symptom, two places to fix, so one entry.

## Detection

A halt at `failing_phase: commit` whose detail names `check-folder-density` and a test file the
run's test writer created. Before a run: count the non-markdown files directly in each
`target_dir` the build set's `test_spec` names (`ls <dir>`); 15 means the next new file is
refused.

## Workaround

Move the new test file (and its helper, if it imports one by relative path) to a folder that the
hook accepts, re-run the tests, set `work_status: done` again (the lane rolled it back), and
commit by hand.

## Fix direction (not decided)

1. Pre-pass: report each candidate test directory's current non-markdown file count, and mark a
   directory at the density cap as full, so the designer can choose another directory or a new
   sub-folder.
2. Test designer: never pick a full directory; for a deployed-step test, prefer the test
   directory of the code file under test over the deploy-map's parent directory.
3. Lane: run the density count over the run's own new files right after the test writer, and halt
   there (or let the writer use a named sub-folder), not after `mark_done`.
4. Size ratchet: `fast-lane-ship.js` cannot grow
   (`KI-BO-20260930-fast-lane-ship-is-649-lines-over-and-cannot-grow`).

**Pattern:** a deterministic limit checked only by the last gate, while the step that chose the
violating path had no way to know the limit.
