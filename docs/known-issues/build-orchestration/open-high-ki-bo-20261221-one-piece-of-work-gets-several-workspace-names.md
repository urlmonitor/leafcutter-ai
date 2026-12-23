---
title: "KI-BO-20261221-one-piece-of-work-gets-several-workspace-names — each workflow derives the workspace kind and slug its own way, so the same epic gets different workspaces from build-epic and build-feature, and finalize and quick-fix share kind 'feature'"
description: "high — build-epic.js:301 turns EPIC-FooBar into epic/epic-foobar; build-feature.js:1593 turns it into epic/foo-bar; finalize-feature.js:481 asks for feature/<argument>; quick-fix.js:242 uses feature/quick-fix-<file>. Nothing records which identity a piece of work was given, so a later workflow can find it only by repeating the same derivation."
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
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261221-finalize-opens-a-new-empty-workspace.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261009-epic-worktree-resolution-is-split-brained.md
---

# KI-BO-20261221-one-piece-of-work-gets-several-workspace-names — no single identity per piece of work

- **Severity:** high. Two workflows driving the same epic work in two different workspaces, and a third, finalize, finds neither. Each lost link costs a duplicate clone and a split drive.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)). `KI-BO-20261009-epic-worktree-resolution-is-split-brained` records an earlier, agent-driven form of the same split.
- **Occurrences:** structural. Found by reading the code on 2026-12-21. The two epic workspaces on this machine (`epic/areachability-judgement-is-about-the-unit-the`, `epic/once-anamed-wrong-version-is-prepared-and`) carry build-feature's slug form.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/workflows-js/` on `origin/main` `3c7739948`: `build-epic.js:301-303`, `build-feature.js:1593-1595`, `build-ticket.js:1371-1373`, `finalize-feature.js:481-482`, `quick-fix.js:242-244`, `fast-lane-ship.js:763-778`, `plan-feature.js:1981`.

## What happens

| Workflow | kind | slug rule | `EPIC-FooBar` gives |
|---|---|---|---|
| build-epic | `epic` | folder name, lower-cased, non-`[a-z0-9._-]` to `-`, max 60 | `epic/epic-foobar` |
| build-feature | `epic` / `ticket` | strip `EPIC-`, split camelCase, lower-case | `epic/foo-bar` |
| build-ticket | `ticket` | ticket file name without `.md` | n/a |
| finalize-feature | `feature` | its argument, lower-cased | `feature/epic-foobar` |
| quick-fix | `feature` | `quick-fix-` + target file name | n/a |
| fast lane | `fastlane` | the AC id, lower-cased | n/a |
| plan-feature | `ac` | component or session slug | n/a |

The maker keys a workspace on (kind, slug), so each row is its own workspace. The work itself (epic folder, ticket, AC) records nothing about which workspace it was given.

## Fix direction

Decision D4 of the redesign (2026-12-21): one identity per piece of work. It is derived once, by one rule owned by the maker, from the epic, ticket or AC id, and recorded, so every workflow, finalize included, finds the workspace by that name through `locate`. Kinds are not shared between unrelated kinds of work.

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: workspace-lifecycle flow, steps `create` and `locate` | one identity rule, owned by the maker, recorded with the work | not yet written |
| planned: embedding flows (every workflow that opens or finds a workspace) | each uses that rule and nothing else | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
