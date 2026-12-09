---
title: "A workspace keeps the shim links its project committed, so settings applied after the build survive"
date: "2026-12-09"
time: "17:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "Every new or re-readied DIAGraph workspace refused its first commit with check-output-drift 'scripts/commit_guardian/commit_guardian.json was edited directly', and someone had to run scripts/rebuild_leafcutter.py by hand. The maker did run DIAGraph's declared install command. But its build replaced DIAGraph's committed shim link with a copy, so the command re-recorded the copy's hash, not the hooked file's. The maker's restore then put the link back. The maker now asks its build to leave a link that already leads to the shim's own output in place."
description: "BO-4300b-4-ii (new): scripts/build_shim_env.py kept_link + KEEP_LINKS_ENV; scripts/build_ownership.py resolve_shim_ownership_veto copy branch returns kept_link; templates/scripts/worktree_readiness.py run_install_build sets LEAFCUTTER_SHIM_KEEP_LINKS=1. Test unit_tests/build_orchestration/test_bo_4300b_4_ii.py. Replayed on a clone of DIAGraph (pin 68ab870e): drifted=1 before, drifted=0 after."
commits:
breaking: false
---

## Entry

A project whose install command adds its own settings after the package build lost those
settings from the build record every time the workspace maker set up a workspace. The next
commit was then refused as a direct edit of a build output. The maker's build now leaves the
links the project committed in place. A build a project runs itself is unchanged.
