---
title: "KI-CG-20261222-complexity-routes-unreadable-to-restructuring — when check-complexity cannot read a file's previous version, it still tells the person to bring in the restructuring specialist and emits AUTOFIX_AGENT for it"
description: "medium. A could-not-check outcome (for example a git timeout reading the previous blob) is printed with the same remedy and autofix hint as a real complexity refusal, so a person or the precommit-autofix route is sent to refactor code that was never judged too complex."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/known-issues/commit-guardian/resolved/resolved-high-ki-cg-20260914-contract-guard-crashes-on-diff-bytes.md
---

# KI-CG-20261222-complexity-routes-unreadable-to-restructuring — when check-complexity cannot read a file's previous version, it still tells the person to bring in the restructuring specialist and emits AUTOFIX_AGENT for it

> Index: [commit-guardian.md](../commit-guardian.md). Filename severity is the three-level index
> bucket (`low`); the original grading is the `**Severity:**` line below.

- **Severity:** medium. The commit is refused either way, so nothing unsafe gets in. But the stated
  next step is wrong: a person is told to restructure a function, and the machine-readable
  `AUTOFIX_AGENT: restructuring-specialist` line invites the precommit-autofix route to dispatch a
  refactor for a file that was never measured.
- **Status:** open — no AC.
- **Occurrences:** 1
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `templates/scripts/commit_guardian/check_complexity.py`, `report_refusal()` (around
  lines 205-245 on `origin/main`). It prints every `CouldNotCheck` verdict, then unconditionally
  prints the remedy declaration's next step, the `SKIP=check-complexity` hint for pure moves, and
  `AUTOFIX_AGENT: <declaration agent>`, whether or not any function actually exceeded its ceiling.

**Symptom.** Concluding the merge of `origin/main` `3c7739948` into `fix/retrieval-query-eligibility`
(5,622 staged paths) on a loaded Windows machine, with no function over its ceiling:

```text
🧠 Code Complexity Check Failed

❌ could not check scripts/build_orchestration/_wvp_plan.py: previous version unreadable (the previous lengths could not be read: git could not be invoked (Command '['git', 'cat-file', '-e', '3c7739948...:scripts/build_orchestration/_wvp_plan.py']' timed out after 15 seconds))

Next step: Bring in the restructuring specialist to apply the complexity-reduction skill to the named function; never raise the limit.
   Handled by: restructuring-specialist; skills: complexity-reduction
   A pure move or rename of an unchanged function: commit with SKIP=check-complexity.
AUTOFIX_AGENT: restructuring-specialist
COMPLEXITY_REFUSAL_RECORD: []
```

The refusal record is empty — no function is named — yet the next step speaks of "the named
function". The underlying timeout came from the shared git helper in `_file_size_ratchet.py`, whose
15-second per-call limit is raised to 120 seconds by GE-127b-1-ii (PR #1550, merged d19b36e4a). That removes this
trigger, but any other could-not-check cause (unreadable blob, missing git) still produces the same
misrouted advice.

**Fix direction.**
- When `failed_files` is empty and only `unchecked` verdicts exist, print a could-not-check next step
  instead (what could not be read and why; rerun, or check git), and do not print the remedy
  declaration or `AUTOFIX_AGENT`.
- Keep the refusal (exit 1) unchanged: a file that could not be judged must still not pass.
- Test: run the hook with a staged file whose previous blob lookup fails and assert no
  `AUTOFIX_AGENT` line and no restructuring next step, alongside the could-not-check line.
- Check `check_file_size.py` and `check_doc_length.py` for the same pattern: they share the helper.
