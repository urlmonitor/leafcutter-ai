---
title: "Finalize finds the work's existing workspace instead of creating a new one"
date: "2026-12-22"
time: "15:20"
type: manual
components:
  - finalize
  - build_pipeline
summary: "Builds FIN-100g-5. Run without a handed-in workspace, /finalize-feature <branch-or-name> asked the workspace maker to ensure a feature workspace named after the argument. When no workspace of exactly that name existed (for example when the argument was the full branch name), the maker made a fresh empty one off origin/main and finalize worked there, so the real workspace was never finalized or cleared. The pre-flight now sends one read-only maker locate instead. A refusal (NOT_FOUND, INCOMPLETE) ends the run with an error naming the argument, and nothing is created."
description: "templates/workflows-js/finalize-feature.js: when no location is handed in, the pre-flight sends makerCommand(maker, 'locate', {kind, slug}) through workspaceDispatch (same label workspace-ensure, same answer shape) and accepts it with workspaceAcceptAnswer. An argument '<kind>/<slug>' whose kind is ticket, feature, ac, fastlane or epic locates that kind with the bare slug; any other argument is a feature slug as before. A rejected answer is returned as status error whose reason names the argument. A handed-in location is still confirmed with the maker's verify. AC store: FIN-100g-5 added (L2 under FIN-100g), work_status done, covered by unit_tests/workflows/test_fin_100g_5_finalize_finds_existing_workspace.py (3 covers-tagged tests driving the real workflow through the E2 harness). FIN-100g covered_by gains FIN-100g-5. Tests updated to the new command: test_finalize_feature_preflight_branch_detection.py expects locate instead of ensure, and test_bo_4300e_4.py makes the work's workspace with the real maker before finalize locates it."
commits:
breaking: false
---

## Entry

Finishing a feature now works on the feature's own workspace. Before, if you named the
work by its full branch name, finalize could create a brand-new empty workspace and
finish nothing, leaving the real workspace behind. Now it only looks the workspace up.
If there is none, it stops and says so, and it creates nothing.
