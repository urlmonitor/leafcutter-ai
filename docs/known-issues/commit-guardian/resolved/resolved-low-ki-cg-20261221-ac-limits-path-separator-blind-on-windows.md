---
title: "KI-CG-20261221-ac-limits-path-separator-blind-on-windows — on Windows the AC tree-limits hook matches no staged AC, because it compares backslash source paths with forward-slash git paths, and exits 0 having checked nothing"
description: "medium — check_ac_limits.py decides which ACs are staged with str(node.source_path).endswith(staged_path). On Windows source_path uses backslashes and git's staged paths use forward slashes, so no staged path ever matches, staged_ids stays empty and main() takes its fail-open return 0. A sixth L2 under one L1 (cap 5) passes the local hook; Linux CI still catches it."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-26'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/known-issues/README.md
  - docs/known-issues/commit-guardian/open-high-ki-cg-20260914-ac-hooks-resolve-root-from-cwd.md
---

# KI-CG-20261221-ac-limits-path-separator-blind-on-windows — the AC tree-limits hook checks nothing on Windows

> Index: [commit-guardian.md](../../commit-guardian.md).
> Filename severity is the three-level index bucket (`low`); the
> original grading is the `**Severity:**` line below.

- **Severity:** medium. The guard does nothing on Windows and says nothing about it. An AC tree over its cap passes the local commit hook and fails only later, in Linux CI. CI is the backstop, so the work does not land wrong, but the refusal arrives after the commit and push instead of at them.
- **Status:** RESOLVED 2026-12-26 by `ACS-100c-1-i`: paths are compared with forward slashes on both sides, and the hook says on stderr when it checked none of the staged AC files. Test: `TestStagedPathMatching` in `unit_tests/commit_guardian/test_ac_limits_staged_path_matching.py`. The text below describes the code before the fix.
- **Occurrences:** 2 · **First seen:** 2026-12-21 · **Last seen:** 2026-12-23
- **Where:** `scripts/commit_guardian/check_ac_limits.py:744`, in `main()`. The same line is in the template `templates/scripts/commit_guardian/check_ac_limits.py:744` and in the deployed copy `.leafcutter/scripts/commit_guardian/check_ac_limits.py`, which `.pre-commit-config.yaml:328` runs. This is the tree-limits checker, not the ticket checker `hooks/check_ac_limits.py` (see `KI-CG-20261116-ticket-ac-limits-override-passes-silently`).

## The mechanism

1. `main()` gets the staged AC paths from git. Git always writes them with forward slashes (`docs/acceptance-criteria/.../X.yaml`).
2. It decides which loaded AC nodes are staged by suffix match (`check_ac_limits.py:744`):

   ```python
   if str(node.source_path).endswith(staged_path.lstrip("/")):
   ```

   `node.source_path` is a `pathlib.Path`. On Windows `str()` renders it with backslashes, so no forward-slash staged path is ever a suffix of it.
3. `staged_ids` stays empty, and `main()` takes the fail-open branch at `:749-751` ("Staged files did not match any known AC nodes -- fail open") and returns 0. `_check_limits` never runs, so the caps (`_MAX_L2_PER_L1 = 5` at `:116`) are never applied.

On Linux both sides use `/`, the match works, and the cap is enforced.

## Seen

2026-12-21, workspace `ac/langgraph-token-efficient-execution` on Windows 11. An agent staged a temporary sixth L2 under one L1 (cap 5). The hook still exited 0. On Linux CI the same cap refuses such a tree.

2026-12-23, workspace `ac/human-work-hub` on Windows 11. 34 L2s stood under BO-4600a (cap 5) and the
hook exited 0. Calling its check function directly reported `child_count=34, limit=5`. The tree was
split before the commit.

## Fix direction

- Compare normalised paths: `node.source_path.as_posix()` (or a `Path` relative to the repo root compared with `PurePosixPath(staged_path)`), not `str(...)`.
- Make the fail-open at `:749-751` say so on stderr when AC files were staged but none matched. That case means the matching is broken, not that there is nothing to check.
- Add a test that runs the match with a Windows-style path (for example `PureWindowsPath`) against a forward-slash staged path, and one that stages a sixth L2 and expects exit 1.
