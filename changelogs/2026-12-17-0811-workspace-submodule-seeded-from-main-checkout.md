---
title: "A new workspace gets the package submodule from the main checkout's own copy instead of downloading it"
date: "2026-12-17"
time: "08:11"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "Builds BO-4300b-2-v. A workspace is a local clone of the main checkout, so its .git/modules starts empty, and the maker's bare git submodule update --init cloned the package's whole history from the .gitmodules address. In DIAGraph that was about 50 s of a 124 s worktree.py ensure, past the 120 s tool timeout. When the main checkout's own store for the submodule already holds the recorded commit, the maker now seeds the submodule from that store and then points its origin back at the .gitmodules address. Otherwise the network update runs as before."
description: "templates/scripts/worktree_install.py: init_package_submodule walks (name, path) pairs from the new _submodules helper; submodule_paths keeps its signature and output. New _main_checkout_store returns the main copy's git directory (rev-parse --absolute-git-dir) only when the workspace index records a gitlink for the path, the main copy is a repository of its own, and cat-file -e <pin>^{commit} succeeds there. New _submodule_fetch_steps then returns git submodule init -- <path>; git -c protocol.file.allow=always -c submodule.<name>.url=<store> submodule update -- <path>; git submodule sync -- <path>. With no such store it returns the old single git submodule update --init -- <path>. Each step that fails raises InstallSetupError quoting git, so the answer is BOOTSTRAP_FAILED as before, and the message for the network path is unchanged. No --reference is used, so no alternates link is left. Tests: unit_tests/build_orchestration/test_bo_4300b_2_v.py (new, runs the deployed maker against real repositories). One test moves the package hub away after the main checkout is set up; ensure answers ok, the submodule sits at the pin with a clean tree, its origin and the superproject's submodule URL are the .gitmodules address, its git dir is inside the workspace, and it has no alternates file. That test fails on the old code (BOOTSTRAP_FAILED: the hub does not exist). The other test records a package commit only the hub holds and checks that it is still fetched from the hub. AC store: BO-4300b-2-v is added, done, covered by that file. BO-4300b-2 covered_by gains it."
commits:
breaking: false
---

## Entry

Making a new workspace in a project that keeps the tools as a git submodule is faster now,
and no longer needs the network for that step. Before, every new workspace downloaded the
tools' whole history again, even though the project's own checkout already had it. In
DIAGraph that download took about 50 seconds, and pushed workspace creation past two
minutes. Now the workspace copies the submodule from the project's own checkout when that
checkout already has the version the project records. The workspace's copy still points
at the usual remote address and has its own storage, so nothing is shared with the main
checkout. If the main checkout does not have that version, the workspace downloads it as
before.
