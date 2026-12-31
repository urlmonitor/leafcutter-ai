---
title: "KI-BO-20261221-finalize-opens-a-new-empty-workspace — finalize-feature asks the maker for a 'feature' workspace named after its argument, while builds record theirs as 'epic' or 'ticket', so it opens a fresh workspace from origin/main and finalizes that instead of the built work"
description: "high (blocker in effect, not yet seen in a run) — finalize-feature.js:481-486 calls workspaceEnsure with kind 'feature' and a slug made from its argument. build-epic, build-feature and build-ticket record the work as kind 'epic' or 'ticket' with their own slugs. The maker therefore answers with a new line of work, branch feature/<slug>, cut from origin/main, and every later step (PR, merge, removal) acts on that empty workspace."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - build_orchestration
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-one-piece-of-work-gets-several-workspace-names.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261009-epic-worktree-resolution-is-split-brained.md
---

# KI-BO-20261221-finalize-opens-a-new-empty-workspace — finalize finalizes a workspace it just made, not the built work

- **Severity:** high, a blocker in effect. Finalize cannot reach the workspace of any work a build workflow produced. Not yet seen in a run. Found by reading the code on 2026-12-21.
- **Status:** open, **partly mitigated 2026-12-22** by PR #1559 (AC `FIN-100g-5`): finalize's pre-flight no longer calls `ensure`. It sends one read-only `locate` (`<kind>/<slug>` names that kind's workspace, a bare argument a feature slug) and ends with an error naming the argument when the maker answers NOT_FOUND, so it can no longer finalize an empty workspace it just made. Still open: a bare argument such as `EPIC-FooBar` is looked up as a feature slug, so finalize reaches a build's workspace only when the person passes its kind (`epic/...`, `ticket/...`); one identity per piece of work (decision D4) is not built. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. True of every finalize run against maker-built work.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/finalize-feature.js:481-486` on `origin/main` `3c7739948`.

## What happens

```js
const finalizeSlug = (epicArg || "finalize-feature").toLowerCase()...;
const finalizeWorkspace = await workspaceEnsure("Pre-flight", { kind: "feature", slug: finalizeSlug, ... });
const BRANCH = workspaceBranch(finalizeWorkspace.answer);
const WORKTREE_ROOT = finalizeWorkspace.workspace_path;
```

The builds record the same work under other identities:

| Workflow | kind | slug for `EPIC-FooBar` |
|---|---|---|
| build-epic.js:301-303 | `epic` | `epic-foobar` |
| build-feature.js:1593-1595 | `epic` / `ticket` | `foo-bar` |
| build-ticket.js:1371-1373 | `ticket` | ticket file name |
| finalize-feature.js:481-482 | `feature` | the argument, lower-cased (`epic-foobar`) |

No build uses kind `feature`, so the maker never finds the built workspace. It opens a new line of work, `feature/<slug>`, from `origin/main` (`line_of_work: new`). `BRANCH` and `WORKTREE_ROOT` then name that empty workspace. Step 1 looks for a PR of `feature/<slug>`, step 4 merges whatever that finds, and step 7 removes the new workspace. The built workspace is left where it was.

Kind `feature` is also what quick-fix uses (`quick-fix.js:244`, slug `quick-fix-<file>`), so a finalize named exactly after a quick-fix slug would reach it by coincidence.

## Fix direction

Decision D4 of the redesign (2026-12-21): one identity per piece of work. The workspace is named after the epic, ticket or AC and recorded, and every workflow, finalize included, finds it with the maker's `locate` by that name. Finalize never calls `ensure`.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). The product truth is drafted next. When its ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| BO-4400g (L1) | "the right workspace goes" | todo |
| planned: workspace-lifecycle flow, step `locate` | one identity per work, found by name | not yet written |
| planned: finalize-feature v2 flow, step `find-workspace` | finalize locates, never ensures | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
