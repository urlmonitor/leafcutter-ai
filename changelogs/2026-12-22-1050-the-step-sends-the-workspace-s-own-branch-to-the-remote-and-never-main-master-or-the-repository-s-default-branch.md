---
title: "The step sends the workspace's own branch to the remote, and never main, master or the repository's default branch"
date: "2026-12-22"
time: "10:50"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
summary: "Builds BO-4500c-3 and its four children. The shared review step open_pr.py reads the default branch from the remote's symbolic HEAD, refuses main, master, the remote's default and the hosting service's default, refuses a branch with nothing the base lacks, tells a rejected push apart from other push failures, and confirms a new review by listing the reviews for its branch."
description: "templates/scripts/open_pr.py: _default_branch now asks the remote (git ls-remote --symref origin HEAD) and fails with step_default_branch_unreadable when it cannot, instead of reading gh. The hosting service's default (gh repo view) is read by the new _hosting_default_branch and only widens the protected set; it never picks the base. New _has_nothing_to_deliver fetches the base from origin and refuses with policy_nothing_to_deliver when the branch adds no commit; a failed fetch or count is step_probe_failed. _push classifies step_push_rejected by the '! [rejected]' marker rather than any occurrence of the word. _confirm returns the one open review listed for the head branch, raises step_probe_ambiguous when more than one is listed, and the opened answer reports the listed number and URL. Tests: unit_tests/scripts/open_pr/ gains a support module and six test files covering BO-4500c-3, -3-i to -3-iv and BO-4500c-4. AC store: BO-4500c-3 and its four children are done; BO-4500c-1 and BO-4500c-4, pulled in as prerequisites, stay todo."
breaking: false
---

## Entry

The shared review step now sends only the workspace's own branch. It works out the
repository's default branch by asking the remote, not from a local record or an assumed
`main`. It refuses `main`, `master` and the default branch. It also refuses a branch that
holds nothing the base lacks, so no empty review is opened. When it opens a review, it
reports the review it can actually see listed for the branch.
