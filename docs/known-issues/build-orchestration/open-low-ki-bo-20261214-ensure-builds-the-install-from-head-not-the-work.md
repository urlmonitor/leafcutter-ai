---
title: "KI-BO-20261214-ensure-builds-the-install-from-head-not-the-work — on a workspace with uncommitted template edits, worktree.py ensure answers status ok and the build prints Up-to-date, but the install was built from HEAD's templates, so the edits never reach it and the next drift check refuses; asking the maker again, the documented remedy, cannot fix it"
description: "medium — reproduced 2026-12-14 on origin/main 511e1f8b4. An uncommitted edit to templates/agents/test-runner.md in a scratch workspace was set aside to HEAD for the readiness build, the build reported Up-to-date: 863 files (unchanged), the edit was put back, and the ensure answer was status ok with build_ok true; the deployed .claude/agents/test-runner.md did not contain the edit. Our docs say a stale install is cleared by asking the maker again; the maker's own set-aside makes that impossible while the edit is uncommitted."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - build_orchestration
  - worktree_manager
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261025-halted-epic-resume-refused-on-new-template-sources.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261025-bare-build-drifts-from-the-maker-build.md
  - docs/known-issues/build-pipeline/open-low-ki-bp-20261009-epic-worktree-install-goes-stale-per-ticket.md
  - docs/how-to/get-a-workspace.md
---

# KI-BO-20261214-ensure-builds-the-install-from-head-not-the-work — the maker's rebuild never sees uncommitted template edits

> Filed 2026-12-14. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. Nothing wrong lands: the drift gate refuses. But the answer is `status ok`,
  the build says `Up-to-date`, and the remedy the repo documents for a stale install (ask the
  maker again, `docs/how-to/get-a-workspace.md`; root `CLAUDE.md`, "Feedback sink reachable") is a
  no-op for exactly the case it is prescribed for. A caller is left to find the hand-run build
  with the maker's exact arguments (see KI-BO-20261025-bare-build-drifts-from-the-maker-build).
- **Status:** open, no AC.
- **Occurrences:** 1 reproduced, 2026-12-14, `scratch/ki-merge-agent-findings`, `origin/main`
  `511e1f8b4`. Reported earlier the same day from a merge drive as "ensure says Up-to-date and
  check-build-drift then blocks commits"; this entry is the confirmed cause.
- **First seen:** 2026-12-14 · **Last seen:** 2026-12-14
- **Where:** cited on `origin/main` `511e1f8b4`:
  - `templates/scripts/worktree.py:127` (`_install_and_mark`): for any workspace that is not
    `created`, `prove_ready` (the install build and canaries) runs inside
    `wes.work_set_aside(workspace_path)`.
  - `templates/scripts/worktree_ensure_state.py:349-376` (`work_set_aside`): copies every changed
    tracked file to `.leafcutter/rescue`, runs `git reset -q HEAD --` and `git checkout HEAD --` on
    them, yields, and writes them back byte for byte afterwards.
  - `templates/scripts/worktree_readiness.py:53-92` (`run_install_build`) and
    `templates/scripts/worktree_install.py:163`: the build is `build.py --target-dir <ws>
    --config-path <cfg>`. No `--force` is needed: a default build overwrites changed files
    (`scripts/build.py:1791`, `effective_force = not args.no_overwrite`). It simply builds from
    the tree it is given, which is HEAD's.

## Symptom

1. A workspace holds an uncommitted edit to a template the install is built from
   (`templates/agents/*.md`, `templates/scripts/commit_guardian/*.py`).
2. `worktree.py ensure --kind <k> --slug <s>` for that workspace answers `status: ok`,
   `workspace_action: re-readied`, `bootstrap.build_ok: true`. The build log says
   `Up-to-date: 863 files (unchanged)`.
3. The deployed copy lacks the edit, while the template has it. check-build-drift compares
   exactly those two and refuses the next commit (scope per
   KI-BP-20261009-epic-worktree-install-goes-stale-per-ticket; the hook itself was not run in the
   reproduction below).

## Reproduction (2026-12-14)

1. Workspace `scratch/ki-merge-agent-findings`, clean at `511e1f8b4`. Append the line
   `REPRO-MARKER-KI` to `templates/agents/test-runner.md`.
2. `python3 <repo>/templates/scripts/worktree.py ensure --kind scratch --slug ki-merge-agent-findings`.
3. Result: `"status": "ok"`, `"workspace_action": "re-readied"`, `Up-to-date: 863 files`.
   `grep -c REPRO-MARKER-KI` gives 1 in `templates/agents/test-runner.md` and 0 in
   `.claude/agents/test-runner.md`.
4. The edit was reverted by hand afterwards.

A re-ready of a `feature` workspace with an uncommitted edit to a tracked doc also answered `ok`
(no refusal, no exit 2); the code path at `worktree.py:127` is the same for every kind.

## Mechanism

The set-aside exists so the build and the canaries run on a clean tree (`worktree_ensure_state.py`
docstring). The consequence is that the install is always built from committed templates. When the
work's edits are put back, the install and the templates disagree, and nothing in the answer says
so: `checks.tree_clean` and `working_tree_clean` are re-read after the put-back and say only that
the tree is back as it was.

This is the same set-aside that causes
KI-BO-20261025-halted-epic-resume-refused-on-new-template-sources, seen from the other side. There
a new untracked source makes the build refuse. Here a modified tracked source makes the build
succeed on stale input.

## Workaround

Commit the template edit (a local commit is enough), then ask the maker again; or run the build by
hand with the maker's arguments:

```
LEAFCUTTER_SHIM_STRATEGY=copy python3 <ws>/scripts/build.py --target-dir <ws> \
  --config-path <ws>/.leafcutter/derived_skills_config.json --log-root <recorded root>
```

then `git restore` any tracked generated file it dirtied (see
KI-BP-015 for the card).

## Fix direction

1. Have the answer say what it did: when `work_set_aside` set files aside, add the list (or its
   count) to `bootstrap` and a `built_from: head` note, so `ok` no longer reads as "the install
   matches the work".
2. Refuse or warn when a set-aside path is inside check-build-drift's scope, because the install
   cannot be made to match it by a rebuild.
3. Or build with the work's tracked template edits in place and restore only the generated files
   the build dirties, as `restore_build_changes` already does for the cards.

**Pattern:** a "safe to ask again" operation that is safe because it ignores the one input that
makes asking again necessary.
