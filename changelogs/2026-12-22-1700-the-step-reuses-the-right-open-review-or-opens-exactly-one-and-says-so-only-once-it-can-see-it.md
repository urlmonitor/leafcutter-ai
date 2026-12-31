---
title: "The step reuses the right open review or opens exactly one, and says so only once it can see it"
date: "2026-12-22"
time: "17:00"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
summary: "Builds BO-4500c-4 and its seven children plus BO-4500c-1-ii. The shared review step open_pr.py never reads a failed look-up as 'no review', ignores merged and fork reviews, picks the review on its base, reuses a review another caller opened meanwhile, falls back to REST only on the Enterprise Managed User denial, publishes the caller's title and body unchanged, targets the configured repository, and answers opened or reused only after it sees the remote branch at the head commit and the review listed."
description: "templates/scripts/open_pr_review.py (new): look-up, choice, creation and confirmation. A look-up that fails or prints anything but a list of well-formed reviews is step_probe_failed; merged, closed and cross-repository reviews are ignored; among several open reviews the one on the step's base is chosen, else step_probe_ambiguous names them; after a failed creation the step looks once more and reuses a review that appeared; the REST fallback runs only when one output holds both 'Enterprise Managed User' and 'createPullRequest', sends the body from the file and never retries; confirmation compares the remote branch with the workspace HEAD and repeats the look-up confirmation_attempts times, confirmation_interval_seconds apart, and the answer's number and address come from that look-up. templates/scripts/open_pr_session.py (new): Session and the child runner, moved out of open_pr.py. templates/scripts/open_pr.py: body file judged by its bytes with one code per fault; a blank title, or a title file that cannot be read, is policy_title_missing (it used to invent codes outside the contract and end step_internal_error); a title file loses only its one trailing newline; the REST target is the configured owner/name, else origin; an origin on a drive path (C:/...) is step_repo_unresolved instead of being read as an ssh host named C. templates/scripts/open_pr_config.py: github_delivery.repository must be owner/name; the bootstrap answer carries all eleven answer keys; the contract's shape is checked key by key as the schema does. config/open_pr_step.json and its schema: new keys emu_denial_marker and confirmation_interval_seconds (2); confirmation_attempts is 3, matching BO-4500c-4-vi's '3 re-reads 2 seconds apart'. docs/architecture/diagrams/c3-041: sequence diagram of one call, linked from the build-orchestration page. Tests: unit_tests/scripts/open_pr/review/ holds a support module and seven test files (one per AC), and unit_tests/reference/ a test that checks the diagram's exit labels against the contract. AC store: BO-4500c-4 and its seven children are done; their notes and key names now describe the built step (order of one call, confirmation_attempts / confirmation_interval_seconds, emu_block_marker + emu_denial_marker, step_time_limit_seconds). BO-4500c-1-ii stays todo: its key names are aligned with the built contract, and always_protected_branches, awaited_input_markers and statuses are not built yet. BO-4500c-1 stays todo."
breaking: false
---

## Entry

The shared review step now finishes the job it starts. It never opens a second review
because a look-up failed or a review was merged, it ignores reviews from forks that share
the branch name, and if another caller opened the review a moment earlier it reuses that
one. It publishes the caller's title and description exactly as given. It says "opened"
or "reused" only when it can see the branch on the remote and the review in the listing.
