---
title: "KI-CG-20261214-contract-shrinking-rejudges-branch-commits-on-merge — on a merge of main into a branch, check-contract-shrinking takes the weakening half from the diff against MERGE_HEAD and the production half from the diff against HEAD, so test rewrites the branch already committed (and the guard already allowed) are combined with main's production changes and every such merge is refused"
description: "high — _get_weakening_diff returns the authored change's diff_text during a merge (check_contract_shrinking.py:508). _authored_change builds that from 'git diff --cached MERGE_HEAD' (:298, :361), which holds the branch's whole contribution since the merge-base. The production half is 'git diff --cached' against HEAD (:430-449), which holds main's side. A branch that renamed or skipped a test in a tests-only commit can never merge main again without rewriting its history. Twice in DIAGraph, 2026-12-07 and 2026-12-10."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/known-issues/README.md
  - docs/architecture/adrs/ADR-038-commit-guardian-shared-change-set-derivation.md
---

# KI-CG-20261214-contract-shrinking-rejudges-branch-commits-on-merge — every merge of main is refused after a tests-only commit

> Index: [commit-guardian.md](../commit-guardian.md).
> Filename severity is the three-level index bucket (`high`); the
> original grading is the `**Severity:**` line below.

- **Severity:** high. No conflict resolution and no split into more commits can satisfy the
  guard, because the change it objects to is already in the branch's history. The only ways out
  are `SKIP=check-contract-shrinking` or rebuilding the branch from main. The guard's own advice
  ("fix the test in a separate commit with no production code changes") is what triggers it.
- **Status:** open, no AC.
- **Occurrences:** 2 (DIAGraph: `fastlane/svc-600a-5`, PR #599, 2026-12-07;
  `epic/acatalogue-load-into-the-shared-service` merging origin/main, 2026-12-10). ·
  **First seen:** 2026-12-07 · **Last seen:** 2026-12-10
- **Where:** `templates/scripts/commit_guardian/check_contract_shrinking.py`: `_get_staged_diff`
  (`:430-449`), `_get_weakening_diff` (`:478-508`; returns `authored.diff_text` at `:508`),
  `_scan_diff` (`:511-560`), the verdict in `main` (`:618-620`). The unused stricter scope
  `_merge_scoped_paths` is at `:357-399`. `templates/scripts/commit_guardian/_authored_change.py`:
  `_build_authored_change` (`:281-316`; `git diff --cached <ref>` at `:298`) and
  `_derive_authored_change` (`:319-369`; the "Deliberately NOT intersected with 'differs from
  HEAD'" comment at `:350-360`, `ref_expr = scope_ref(...)` at `:361`). Deployed under
  `.leafcutter/scripts/commit_guardian/` with the same line numbers. Verified on origin/main
  `3324a5d54`.

## Mechanism

1. The guard refuses when the staged change holds both a production change and a test weakening
   (a deleted test function or file, an added `pytest.skip` or `xfail`).
2. The production half is always the full `git diff --cached`, the index against `HEAD`
   (`_get_staged_diff`, `:430-449`). During a merge into a branch, `HEAD` is the branch tip, so
   this half holds main's production changes. The docstring says that is deliberate.
3. The weakening half, during a merge, is `authored.diff_text` (`:508`). `_derive_authored_change`
   sets `ref_expr = scope_ref(operation_record)`, which is `MERGE_HEAD` while a merge is in
   progress (`:361`). `_build_authored_change` then runs `git diff --cached MERGE_HEAD` (`:298`).
   That compares the index with main's tip, so it holds everything the branch did since the
   merge-base. A test the branch renamed in an earlier commit shows up as `-def test_old` with no
   matching `+def test_old`, so as a deleted test.
4. The comment at `:350-360` says this scope was chosen on purpose: "Deliberately NOT intersected
   with 'differs from HEAD'", so that "the author's own already-committed content" stays in
   scope. GE-120e-1 wanted that for `check_doc_frontmatter.py`. For this guard it combines the
   branch's earlier tests-only commit with main's production change, and then refuses the
   combination.
5. The same file already has the stricter scope: `_merge_scoped_paths()` (`:357-399`) returns the
   "paths differing from BOTH merge parents". It is not used for the weakening half.
6. GE-120e-1's own wording (`GE-120e-1.yaml:20-21`) is "the change set it inspects holds only
   content that differs from **every** state this commit is built on". The code compares with
   one state, `MERGE_HEAD`, not with both `HEAD` and `MERGE_HEAD`.
7. TICKET-20261017-PresenceOnlyMergeAware made the presence-only hooks merge-aware. It explicitly
   left out "check-contract-shrinking's own merge rule (GE-120e-1 deliberately counts the
   branch's earlier work there)", so nothing open covers this.

## Seen (DIAGraph)

**1. 2026-12-07, `fastlane/svc-600a-5` (PR #599).** `a130155a4` was a tests-only commit that
rewrote and renamed PSD route tests. The guard allowed it, because no production file was staged.
After main advanced (36 files under `src/` changed since the merge-base), `git merge origin/main`
conflicted in one route file. The merge commit was refused:

```
[contract-shrinking guard] BLOCKED
Reason: Staged diff contains test-weakening changes concurrent with production code changes.
Violations detected:
  - test function deleted: 'test_pim_slug_unresolved_returns_unfiltered_200'
  - test function deleted: 'test_svc_600a_1_unknown_instrument_returns_empty_not_unfiltered'
  ... (about 230 test functions and 26 test files)
Production files modified:
  - src/diagraph/api/routes/psd/error_codes.py
```

The named functions were rewritten in `a130155a4`, not in the merge. PR #599 was closed and
replaced by PR #602, a fresh branch replayed with `git cherry-pick --no-commit`.

**2. 2026-12-10T08:36Z, `epic/acatalogue-load-into-the-shared-service`, merging origin/main
`5a871e87`.** The hook was run on its own, from the repo root, against the full merge index:

```
$ python3 .leafcutter/scripts/commit_guardian/check_contract_shrinking.py
[contract-shrinking guard] BLOCKED
Violations detected:
  - pytest.skip added: '+        pytest.skip('
  - pytest.skip added: '+                pytest.skip('
  - test function deleted: 'test_edges_created_is_the_sum_over_groups_and_residual'
  - test function deleted: 'test_failing_classify_batch_stops_before_delete_and_reports_failed'
  - test function deleted: 'test_global_unassigned_delete_is_unchanged_and_runs_once_after_last_classify'
  - test function deleted: 'test_unassigned_creation_runs_after_the_single_global_delete'
Test files weakened:
  - tests/etl/test_inf_119c_1.py
  - tests/etl/test_inf_119c_2.py
  - tests/integration/test_inf_121d_2.py
  - tests/integration/test_inf_121e_1.py
Production files modified:
  - (main's changes: .leafcutter/scripts/..., src/diagraph/value_catalogue/statistics.py, ...)
```

All four test files were changed in earlier commits on the branch. The merge touched none of
them. The merge was redone and committed on 2026-12-14 with `SKIP=check-contract-shrinking`.
This run used the real merge index, so it does not depend on the commit-step defect below.

## Reproduce

Not run by the reporter, because direct `git commit` is blocked in the reporting environment.
The steps follow from the code above.

1. On `main`, commit `src/app.py` (`def answer(): return 1`) and `tests/test_app.py`
   (`def test_old_contract(): assert answer() == 1`).
2. `git checkout -b feat`. Rename the test to `test_new_contract` and commit only the test file.
   The guard passes, because no production file is staged.
3. On `main`, change `src/app.py` and commit.
4. On `feat`, run `git merge --no-commit main`, then run `check_contract_shrinking.py` from the
   repo root.
   - Expected today: `BLOCKED`, with `test function deleted: 'test_old_contract'` and
     `Production files modified: src/app.py`.
   - Expected after a fix: exit 0.

Control: deleting a test inside a conflicted file during the merge must still be refused.

## Fix direction

- While `MERGE_HEAD` (or `CHERRY_PICK_HEAD`) is present, take the weakening half from what this
  commit changes on top of the branch: `git diff --cached HEAD`, limited to
  `_merge_scoped_paths()` (the paths that differ from both parents). The branch's earlier commits
  were judged when they were made.
- If `check_doc_frontmatter.py` must keep re-flagging the branch's own earlier files, give that
  one check the wider scope, rather than widening the shared `_authored_change` source for every
  consumer. Update the GE-120e-1 fixture (`unit_tests/portability/ge_120e_1/_support.py:325-331`,
  `test_ge_120e_1_criterion.py:129-169`) and its "verdict on the same commit's own content is
  unchanged" clause to match.
- Add a behavioural test from the repro above, run as a process, with the control case.

## Related, not verified: the commit step builds a merge commit from HEAD plus named paths

Found while reading occurrence 1. Not observed end to end, because the guard refused before any
commit was made.

`templates/scripts/commit_changes.py` `_commit_in_private_index` (`:303-312`) seeds a private
index from the base commit (`read-tree`, `:310`) and adds only the named paths
(`update-index --add --remove`, `:312`). Nothing in `commit_changes.py` handles an in-progress
merge. In occurrence 1 the guard's diff against `HEAD` listed one production file (the named
conflict file), not main's 36. Its diff against `MERGE_HEAD` listed 26 test files that main had
added as "deleted". That fits an index made of the branch tip plus the named paths, with main's
side left out. Since `git commit` still records `MERGE_HEAD` as a second parent, a passing commit
would have written a merge whose tree reverts every unnamed change from main. Suggested
direction: while `MERGE_HEAD`, `CHERRY_PICK_HEAD` or `REVERT_HEAD` is present, either refuse with
a dedicated reason code, or seed the private index from the shared index and require the named
paths to cover every unmerged entry. This may deserve its own entry once someone reproduces it.

**Related.** ADR-038 (the shared change-set derivation this guard reads),
TICKET-20261017-PresenceOnlyMergeAware (the presence-only fix that left this guard out).
