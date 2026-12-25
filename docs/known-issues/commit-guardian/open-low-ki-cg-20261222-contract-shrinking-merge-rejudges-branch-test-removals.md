---
title: "KI-CG-20261222-contract-shrinking-merge-rejudges-branch-test-removals — check-contract-shrinking refuses every catch-up merge of main once the branch has removed tests, even in its own test-only commit that already passed the check"
description: "medium. During a merge the check judges the branch's own, already-committed test removals against MERGE_HEAD and pairs them with main's production changes from the full staged diff, so the conjunction it exists to catch is formed by two changes nobody made in this commit. The only way through is SKIP=check-contract-shrinking, which the commit step drops and auto mode blocks."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/known-issues/commit-guardian/open-low-ki-cg-20260923-contract-shrinking-guard-rename-blind.md
  - docs/known-issues/commit-guardian/resolved/resolved-low-ki-cg-20261116-authored-change-treats-a-failed-git-diff-as-an-empty-change.md
---

# KI-CG-20261222-contract-shrinking-merge-rejudges-branch-test-removals — check-contract-shrinking refuses every catch-up merge of main once the branch has removed tests, even in its own test-only commit that already passed the check

> Index: [commit-guardian.md](../commit-guardian.md). Filename severity is the three-level index
> bucket (`low`); the original grading is the `**Severity:**` line below.

- **Severity:** medium. Nothing unsafe gets in, and the refusal is loud, not silent. But a branch
  that followed the check's own advice ("fix the test in a separate commit with no production code
  changes") is refused again at every later catch-up merge, and the only way through is
  `SKIP=check-contract-shrinking`, which turns the check off for that whole commit. The shared
  commit step drops `SKIP`, and the auto-mode classifier blocks a raw `SKIP=… git commit` even
  after the person approves it, so an agent cannot finish the merge: a person has to run the commit
  by hand.
- **Status:** open — no AC.
- **Occurrences:** 2
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:**
  - `templates/scripts/commit_guardian/_authored_change.py`, `_derive_authored_change()` (line 319
    on `origin/main` 0a0cdf5b1). While a merge is in progress it scopes the change to paths that
    differ from `MERGE_HEAD` (`ref_expr = scope_ref(operation_record)`, line 361). It deliberately
    does not also require a difference from `HEAD` (its comment cites GE-120e-1), so content the
    branch committed earlier counts as authored by this commit.
  - `templates/scripts/commit_guardian/check_contract_shrinking.py`: `_get_weakening_diff()`
    (line 478) takes the test-weakening side from that scoped change, while `_get_staged_diff()`
    (line 430) deliberately takes the production side from the full staged diff against `HEAD`, so
    it includes main's production changes that the merge takes unchanged.

**Symptom.** PR #1560 (BO-4500d-6). The branch removed 15 obsolete tests in a commit of its own,
`a13eccd8a`, that touched only two test files; the check passed it. Both later catch-up merges of
`origin/main` were then refused:

```text
[contract-shrinking guard] BLOCKED
Reason: Staged diff contains test-weakening changes concurrent with production code changes.
Violations detected:
  - test function deleted: 'test_ac_fin100b1_clean_merge_continues_to_step3'
  ... (15 in all)
Test files weakened:
  - unit_tests/workflows/test_fin_100h_refusal_not_success.py
  - unit_tests/workflows/test_finalize_pre_merge_safety_gate.py
Production files modified:
  - scripts/ac_store/_linkage_scope.py
  - scripts/ac_store/linkage_integrity_check.py
  - templates/scripts/open_pr.py
```

Neither merge touched either test file (neither appeared in `git diff --cached --name-only`), and
every listed production file was `origin/main`'s, taken unchanged. Every other commit check passed
on both staged merges. Both were recorded by the person with
`env COMMIT_AGENT_MODE=1 SKIP=check-contract-shrinking git -C <ws> commit -F <msg>`
(`bcfbb327c`, `8bc52c52f`).

Older guidance in the finalize recipes already described this as a merge false positive and
recommended the same surgical skip; it was never filed, so nothing tracked it.

**Fix direction.**
- On the weakening side only, leave out paths whose staged content equals `HEAD`: they were
  committed earlier on this branch and judged by this check then. Keep the production side as the
  full staged diff, as `_get_staged_diff()`'s docstring requires, so an author still cannot take
  main's production edit and skip the tests it broke in the same merge.
- This must stay consistent with GE-120e-1 ("its verdict on the same commit's own content is
  unchanged"): content identical to `HEAD` is not this commit's own. Check that the change does not
  break `unit_tests/commit_guardian/test_ac_limits_merge_scope.py` (ACS-100c-1), which relies on
  the stricter intersection predicate in `_merge_scoped_paths()`.
- Test: in a scratch repo, commit a test removal on a branch, advance `main` with a production
  change, start `git merge main`, and assert the check passes; then also remove a test in the
  merge resolution itself and assert it still refuses.
