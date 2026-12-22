---
title: "KI-BO-20260928-fast-lane-worktree-step-runs-another-clones-script — fast-lane-ship's worktree step gives the agent a cwd-relative script path and no repository anchor, so from a deleted cwd the agent found another leafcutter-ai clone and opened the build worktree inside an unrelated project"
description: "high — the worktree prompt says 'run from the repository root' but never names that root, and setup_ticket_worktree.py resolves the repository from its own file location. When the session cwd was a just-deleted worktree, the worktree-agent located a different clone (inside another project's workspace) and the run created its worktree there. A second run launched from inside a worktree opened its build worktree at worktrees/worktrees/<slug>, because the script takes the linked worktree's toplevel as the repository. Code verified on main at 8ed47463 and ae85a2a1; the incidents are session observation."
type: reference
category: reference
status: active
created: '2026-09-28'
last_updated: '2026-12-21'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20260921-worktree-base-resolver-defaults-to-cwd.md
  - docs/known-issues/ac-driven-dev/open-high-ki-acd-20260927-repo-anchor-picks-the-in-repo-install-copy.md
  - docs/known-issues/commit-guardian/open-high-ki-cg-20260925-shared-root-resolver-accepts-non-repo-workspace-parent.md
---

# KI-BO-20260928-fast-lane-worktree-step-runs-another-clones-script — fast-lane-ship's worktree step gives the agent a cwd-relative script path and no repository anchor, so from a deleted cwd the agent found another leafcutter-ai clone and opened the build worktree inside an unrelated project

- **Severity:** high. The run writes into a repository the user did not point it at. In this occurrence it stopped before any commit or push, but nothing in the workflow would have stopped it: that clone has the same `origin` (`https://github.com/urlmonitor/leafcutter-ai`), so every later check (`base_matches_origin_main`, the AC store lookup, the claim) would have passed against the wrong checkout.
- **Status:** open. No AC.
- **Occurrences:** 3 (fast-lane-ship, 2026-09-27/28, Windows 11; session observation, cleaned up by hand. Fast-lane run `wf_23078e50-7a4`, 2026-09-28, launched from inside a worktree, see Occurrence 2. Fast-lane run `wf_0a56e91e-ffd`, 2026-12-21, resolve step ran another workspace's copy, see Occurrence 3)
- **Reported by:** session leafcutter-6d (closed PR #928; carried over to main with its user's approval). Occurrence 2 added by the operator's session.
- **First seen:** 2026-09-28 · **Last seen:** 2026-09-28
- **Where:** `templates/workflows-js/fast-lane-ship.js:674-700` (the `fastlane-worktree` dispatch) · `scripts/setup_ticket_worktree.py:139-170` (`_git_toplevel`, anchored on `Path(__file__)`) and `:173-252` (`_resolve_installed_layout`) · `:1965-1970` (`create-fastlane-worktree` calls both with no anchor)

## What happened (session observation)

`/fast-lane-ship` was launched while the session's working directory was a worktree that had just been removed. The worktree step did not fail. It opened `fast-lane/<slug>` in `<other-project>/worktrees/`, using the leafcutter-ai clone at `<other-project>/leafcutter-ai` (an adopter project, `Bybit-Trader Live`, that was also open in the session). No commit or push happened. The worktree and branch were removed by hand.

## Mechanism (verified in code, main 8ed47463)

1. The prompt tells the agent: *"Run this single Bash command from the repository root: `python3 {{config.output_root}}/scripts/setup_ticket_worktree.py create-fastlane-worktree "<slug>"`"* (`fast-lane-ship.js:677-678`; deployed as `.leafcutter/scripts/...`). It never says which directory the repository root is. The workflow body has no subprocess access (E2), so it cannot compute one itself, and it does not pass one in `args`.
2. With the cwd gone, the relative path resolves to nothing. The `worktree-agent` went looking for the script and found a copy in another clone. Which copy it ran was not recorded. That clone has no `.leafcutter/scripts/setup_ticket_worktree.py` today (checked 2026-09-28), so it most likely ran the clone's own `scripts/` copy. That part is inference.
3. The script trusts its own location. `_git_toplevel()` runs `git -C <dir of this file> rev-parse --show-toplevel` (`:158-161`). So whichever copy runs decides which repository is used.
4. `_resolve_installed_layout()` then checks whether the clone's parent is a git repository (`:230-240`). `Bybit-Trader Live` is not one (no `.git`, checked 2026-09-28), so the dev layout applies and worktrees go to `<parent>/worktrees/`. That is `<other-project>/worktrees/`, which is that project's own worktree folder.

Nothing in the step compares the resolved repository with the one the user invoked the lane from. The reply schema returns `worktree_path` and `base_matches_origin_main`. Neither can tell one clone of the same remote from another.

## Related, not the same

- `KI-BO-20260921-worktree-base-resolver-defaults-to-cwd`: build-feature omits a start path and resolves against the workspace parent. It fails loudly. This one succeeds in the wrong place (see also Occurrence 2 below).
- `KI-ACD-20260927-repo-anchor-picks-the-in-repo-install-copy`: plan-feature's repo-anchor snippet picks the wrong copy inside the right repository. This one picks a different repository.
- `KI-CG-20260925-shared-root-resolver-accepts-non-repo-workspace-parent`: the same family (root taken from ambient state) in the hooks.

## Occurrence 2 — 2026-09-28, fast-lane run `wf_23078e50-7a4` (`ACD-1600c-4`): the same step, launched from inside a worktree, doubled the `worktrees/` segment

Reported by the operator's session from the run's result. The mechanism below was verified in code
and by running the same `git` probes by hand on 2026-09-28 (main `ae85a2a1`).

The session that launched the run had its working directory in a linked worktree,
`<workspace>/worktrees/<some-worktree>`. The run's result gave
`worktree_path: "<workspace>/worktrees/worktrees/acd-1600c-4"`: a `worktrees/` folder inside the
workspace's `worktrees/` folder. The correct place is `<workspace>/worktrees/acd-1600c-4`. This
time the right repository was used; only the base directory was wrong. The run then halted at the
context bundle (`KI-BO-20260901-1620` Occurrence 5) and stranded its five ACs in that worktree's
store (`KI-BO-20260928-release-decline-reported-as-partial-success` Occurrence 2).

**Mechanism — the same missing anchor, a different wrong answer.**

1. The prompt's relative `python3 .leafcutter/scripts/setup_ticket_worktree.py ...`
   (`fast-lane-ship.js:677-678`) resolves against the agent's cwd. A bootstrapped worktree carries
   its own `.leafcutter/scripts/` copy, so the copy inside the launching worktree runs.
2. `cmd_create_fastlane_worktree` calls `_git_toplevel()` with no anchor (`:1965`), so it anchors on
   the script's own directory (`:158`) and runs `git rev-parse --show-toplevel` (`:161`). In a
   linked worktree that returns the **linked worktree's** root, not the main checkout. The
   function's docstring says it returns "the main repository root" (`:140`); for a linked worktree
   it does not.
3. `_resolve_installed_layout()` (`:1966`) takes that root's parent, `<workspace>/worktrees/`. The
   probe at `:230-240` finds no git repository there (the workspace directory is not one either), so
   the dev layout applies and the base is that parent.
4. `worktrees_dir = worktrees_base / "worktrees"` (`:1970`) is then `<workspace>/worktrees/worktrees/`.

Checked by hand from a worktree on this machine: `git -C <worktree>/.leafcutter/scripts rev-parse
--show-toplevel` prints `<workspace>/worktrees/<worktree>`, not the main checkout, and
`git -C <workspace> rev-parse --show-toplevel` fails with "not a git repository".

**Why this belongs here and not in `KI-BO-20260921-worktree-base-resolver-defaults-to-cwd`.** That
entry is `build-feature.js` calling `worktree_repo_facts.py base` with no path. That helper resolves
`--git-common-dir`, which from inside a linked worktree still finds the main repository, and its
failure is a loud abort when the cwd is outside any repository. This one is `fast-lane-ship.js`
running `setup_ticket_worktree.py` by a cwd-relative path, with the script trusting
`--show-toplevel`, which silently returns the linked worktree. Both take their root from ambient
cwd, but the code, the call site and the failure mode differ.

**Detection, extended.** A returned `worktree_path` that contains `worktrees/worktrees/` is this
defect.

**Workaround, extended.** Launch the fast lane from the main checkout, not from inside any
worktree.

**Fix, extended.** Item 1 below (resolve the repository root once and pass it as an absolute path)
covers this too, provided the root passed is the main checkout. Separately, `_git_toplevel()` should
derive the main checkout from `git rev-parse --path-format=absolute --git-common-dir` (its parent)
rather than from `--show-toplevel`, so that running the script from any linked worktree still puts
new worktrees in the one canonical base. A test should run `create-fastlane-worktree` from inside a
linked worktree and assert the new worktree is a sibling, not a child.

## Occurrence 3 — 2026-12-21, fast-lane run `wf_0a56e91e-ffd` (`TQ-100b-1`): the resolve step ran another workspace's copy of the script

Seen by the operator's session; the command lines are from the process table, the template line
from the deployed `fast-lane-ship.js`.

The run's workspace was `<workspaces>/fastlane/tq-100b-1-rerun`. While its resolve step was running,
clearing the earlier, finished workspace `<workspaces>/fastlane/tq-100b` was refused with
`PROCESS_HOLDS_FILES`. The two holding processes ran
`python .leafcutter/scripts/build_orchestration/fast_lane.py select_connected --ac TQ-100b-1 --ac-root <workspaces>/fastlane/tq-100b-1-rerun/docs/acceptance-criteria --exclude-structural-parent`
with their working directory in the old `tq-100b` workspace: the AC root was the right one, the
script was the old workspace's copy.

**The mechanism differs from Occurrences 1 and 2.** The lane builds this command with an absolute
script path (`` const gateScript = `${worktreePath}/.leafcutter/scripts/...` ``), so the template did
not hand over a relative path. The command that ran was not the command given: the executing agent
shortened the script path to a relative one and ran it from where its shell already was, a
workspace an earlier run had used. The same code was in both copies, so the result was right; with
a stale or differing copy the set would have been resolved by code the run was not built from.

What it adds to the suggested fix: checking the prompt is not enough. The step should verify that
the command it receives back (or the runner's reported command) is the one it sent, and the runner
should run in the target workspace rather than in whatever directory its shell kept.

## Detection

After any fast-lane run, compare the returned `worktree_path` with the repository you launched from. `git -C <worktree_path> rev-parse --git-common-dir` should resolve inside that repository. A path under another project's `worktrees/` is this defect.

## Workaround

Start the session (or `cd`) in a live checkout of the target repository before launching `/fast-lane-ship` or `/fast-lane-build`. Never launch from a worktree that has just been removed.

## Suggested fix

1. Resolve the repository root once, before the worktree step, and put it in the prompt as an absolute path (`cd <root> && python3 <root>/.leafcutter/scripts/...`). Refuse to continue when it cannot be resolved, rather than letting the agent search.
2. Tell the agent in the prompt not to search for the script. A missing script is a refusal (`outcome: null`), not a prompt to find a copy elsewhere.
3. Have `create-fastlane-worktree` accept `--repo-root` and fail when it differs from its own `_git_toplevel()`. The script and the repository it acts on must be the same checkout.

**Pattern:** a step that says "from the repository root" without naming it lets an agent pick the root. Given two clones of the same remote, every identity check the lane has passes on either.
