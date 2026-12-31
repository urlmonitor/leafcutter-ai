---
title: "KI-CG-20261222-contract-shrinking-reads-test-names-inside-strings — check-contract-shrinking matches `def test_` on raw diff lines, so fixture text inside a string literal reads as deleted tests, and it refuses the very shrink the file-size ratchet demands"
description: "medium — _find_deleted_tests runs _REMOVED_TEST_DEF_RE / _ADDED_TEST_DEF_RE over raw diff text, strings included. On 2026-12-22 (TQ-700f-1, commit 2747f4a65) nine one-function fixture files that a test wrote from triple-quoted f-strings were moved behind a helper that builds the same text from the function name; the guard reported nine deleted tests while the file's real test count stayed 16. The move was demanded by check-file-size in the same commit, so the two guards could not both pass; resolved by a user-approved SKIP=check-contract-shrinking."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/known-issues/README.md
  - docs/known-issues/commit-guardian/open-low-ki-cg-20260923-contract-shrinking-guard-rename-blind.md
---

# KI-CG-20261222-contract-shrinking-reads-test-names-inside-strings — fixture text inside a string reads as deleted tests

> Filed 2026-12-22. Index: [commit-guardian.md](../commit-guardian.md). Filename severity is
> the three-level index bucket (`low`); the original grading is the `**Severity:**` line below.

- **Severity:** medium. Nothing wrong is committed, but the false positive collides with
  another guard, so the only way through is to skip it. That is the same erosion the
  rename-blind entry describes.
- **Status:** open, no AC.
- **Occurrences:** 1 (2026-12-22, TQ-700f-1 commit `2747f4a65` on `ac/tq-700-run-tests`).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `templates/scripts/commit_guardian/check_contract_shrinking.py`.
  `_REMOVED_TEST_DEF_RE` / `_ADDED_TEST_DEF_RE` (:134-135) are
  `^[-+]\s*(?:async\s+)?def\s+(test_\w+)` over the raw diff. `_find_deleted_tests`
  (:152, sets at :165-166) reports `removed - added`. Nothing checks whether the matched
  line is code or the inside of a string literal.

## What happened

`unit_tests/build_orchestration/test_bo2400a_3_amended_red_baseline.py` wrote one-function
test files into a scratch tree, each spelled out inline:

```python
_write(
    test_root / "test_red_a.py",
    f"""\
    def test_red_a():
        # covers: {ac_id}
        assert False, "not yet implemented"
    """,
)
```

`check-file-size` refused the commit because that file had grown, so
restructuring-specialist moved the nine bodies behind a helper,
`write_covering_test(test_root, "test_red_a", ac_id)`, in the new
`_bo2400a3_support.py`. The helper builds the same text with `f"def {func_name}():..."`.
The written files are byte-identical, the assertions are untouched, and the file holds 16
tests before and after.

`check-contract-shrinking` matched the nine removed `-    def test_...():` string lines
and found no added line naming them (the helper's line is `def {func_name}`). It refused the
commit for deleting `test_red_a`, `test_red_b`, `test_green_a`, `test_green_b`,
`test_only_red`, `test_a_early_green`, `test_z_later_red`, `test_new_red` and
`test_new_green`.

## Why it matters

1. **Two guards, no path between them.** The size ratchet demanded the shrink, and the
   shrink is what the contract guard refuses. Splitting the work across commits does not
   help either: the shrink must land in the commit that grew the file.
2. **The remedy is the skip.** The commit went through with a user-approved
   `SKIP=check-contract-shrinking` for that one commit. It was right this time, but a guard
   that needs skipping on a pure refactor teaches the skip.

## Detection

A refusal that names test functions which never existed as collected tests in the staged
file: `grep -n "def <name>" <file>` on the parent finds them only inside a string literal, or
`pytest --collect-only -q <file>` gives the same count before and after.

## Workaround

Confirm the named tests are fixture text (collect-only count unchanged), then ask the user
for a one-commit `SKIP=check-contract-shrinking` and record the reason in the commit message.

## Fix direction

Not implemented.

- Judge the staged file's structure, not its diff text: parse both sides with `ast` and
  compare the module's and classes' `test_*` function names. String contents are never
  definitions.
- Or, cheaper: also compare the collected test count per file (`--collect-only`), and only
  refuse when the count dropped.

**Related.** [KI-CG-20260923-contract-shrinking-guard-rename-blind](open-low-ki-cg-20260923-contract-shrinking-guard-rename-blind.md)
is the same guard's name-correlation blind spot (a rename reads as a deletion). This entry is
a different cause on the same code path: the matched line was never a definition.
[KI-CG-20260923-ratchet-has-no-escape-for-unsplittable-files](open-high-ki-cg-20260923-ratchet-has-no-escape-for-unsplittable-files.md)
is the size ratchet's side of guard collisions.

**Pattern:** a guard that reads source as text decides about code from bytes that are data.
