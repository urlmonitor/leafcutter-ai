---
title: "The pull-request agent delivers a branch only through the shared review step"
date: "2026-12-31"
time: "13:00"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
  - llm_authoring
summary: "Builds BO-4500c-5-v. The pull-request agent no longer pushes, opens the review with gh pr create or writes a heredoc description: it runs open_pr.py once and relays the step's answer in a {status, review_answer, earlier_answers} envelope. A dispatch that states the route line never stops for confirmation; a person's direct call still shows the draft and waits for a yes."
description: "templates/agents/pull-request.md (425 to 245 lines): one fenced command runs .leafcutter/scripts/open_pr.py with the workspace, title file and description file quoted; when no description file arrives the agent drafts one to the PR writing standards and writes both files outside the tracked tree. The route/person split is keyed on the stated line 'Dispatched by a route: the route's own gate has been passed.', never on context. On step_push_rejected the conflict path runs at most once, then one fresh call of the step, the earlier answer going into earlier_answers. The Merge-State Poll Gate and gh pr merge stay and take the number from review_answer.pr_number. Removed: the unconditional Confirmation Contract, the remote precondition step, the push flow, the gh pr create section, the heredoc body and the hand commit and push of ticket sign-offs (sign-off edits are now left staged for the caller's commit step). Tests: unit_tests/agents/test_bo4500c_5_v_pull_request_agent_runs_step.py, nine template-text and deployed-layout checks, each proven first on a good sample and on samples of the named wrong versions. AC store: BO-4500c-5-v done; BO-4500c-5 stays todo."
breaking: false
---

## Entry

The pull-request agent now opens a review only by running the shared review step and passing its
answer back unchanged. It no longer switches accounts, pushes or creates the review by its own
recipe. When a build route sends it work, it does not stop to ask for confirmation; when a
person calls it directly, it still shows the draft and waits for a yes.
