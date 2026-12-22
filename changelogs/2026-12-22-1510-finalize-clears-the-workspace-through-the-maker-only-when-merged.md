---
title: "Finalize clears the workspace through the workspace maker, and only once the pull request is merged"
date: "2026-12-22"
time: "15:10"
type: manual
components:
  - finalize
  - build_orchestration
summary: "Builds BO-4300g-3-ii. Step 7 of /finalize-feature asked a worktree agent in free text to remove the workspace and counted the step done whatever came back. Step 5 also checked out main inside the workspace, so the maker could no longer recognise the workspace as the work's own and answered NOT_FOUND. Step 7 now reads the pull request state with one gh command and, only when it is MERGED, sends one workspace-maker remove --path command. Any other state, an unreadable state, a maker refusal or an unusable reply keeps the workspace and the run says why. Step 5 fetches origin/main without switching the workspace's branch."
description: "templates/workflows-js/finalize-feature.js: new readPrState (one shell step 'gh pr view <n> --json state --jq .state', label step-7-pr-state; only OPEN, MERGED or CLOSED with exit 0 is accepted) and clearWorkspaceThroughMaker (resolveRepoAnchoredMakerPath, then one makerCommand(maker, 'remove', {path}) shell step, label step-7-clear-workspace; counted removed only when the maker answers status ok with exit 0). The worktree-agent removal dispatch, its conflict_pids halt and the separate step-7-pr-merged-probe are gone; announceUnpublishedLearnings now takes the merged flag. The result gains workspace_clearing {path, status removed|kept, code, removed_path, reason} and the final message states whether the workspace was cleared or kept and why. Step 5 runs 'git -C <ws> fetch origin' and 'git -C <ws> log -1 --oneline origin/main' instead of checkout main and pull. AC store: BO-4300g-3-ii added (L3 under BO-4300g-3), work_status done, covered by unit_tests/workflows/test_bo_4300g_3_ii_finalize_clears_through_maker.py (5 covers-tagged tests driving the real workflow through the E2 harness). BO-4300g-3 covered_by gains BO-4300g-3-ii. test_inf_700a_5_i_finalize_teardown.py and test_tq_600a_13_xx_finalize_hold.py are updated to the new step labels and replies."
commits:
breaking: false
---

## Entry

Finishing a feature now clears its workspace only when the pull request is really
merged, and it does so through the workspace maker, which refuses to delete work that
is not safe to lose. If the pull request is still open, was closed without merging, or
its state cannot be read, the workspace is kept and the run says why. A refusal from the
maker, for example because the workspace still holds unpushed commits, is passed on as
it is instead of being reported as a successful clean-up.

Finalize also no longer switches the workspace to main after merging, which used to stop
the maker from recognising the workspace at all.
