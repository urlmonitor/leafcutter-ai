---
title: "The review step never waits for a person, reads every rule from its contract, and has a reference page"
date: "2026-12-23"
time: "12:00"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
  - documentation_system
summary: "Builds BO-4500c-1 and its four children. The shared review step open_pr.py ends a would-be question as failed step_awaited_input, kills a hanging child and everything it started at one deadline for the whole call (step_timed_out), answers step_gh_output_unreadable for gh output it cannot read, and reads its statuses, protected branches and prompt texts from config/open_pr_step.json. docs/reference/shared-review-step.md documents the inputs, the answer and every reason code for any caller."
description: "templates/scripts/open_pr_session.py: children start in their own process group with stdin closed; GH_PROMPT_DISABLED=1 is set beside GIT_TERMINAL_PROMPT=0; a failed child whose output holds one of awaited_input_markers (matched without regard to case) is failed step_awaited_input with the question in detail; one deadline (step_time_limit_seconds) covers the whole call and on expiry the child's process group is killed (step_timed_out); json_out checks the shape it asked for (step_gh_output_unreadable). templates/scripts/open_pr.py: always_protected_branches from the contract instead of main/master in code; the hosting default branch is read strictly. templates/scripts/open_pr_config.py: statuses, always_protected_branches and awaited_input_markers are required and shape-checked; compose() accepts only a status the file lists. config/open_pr_step.json and its schema: the three keys added (answer_version stays 1). docs/reference/shared-review-step.md (new): inputs, answer keys, what each status fills and what a caller does next, every reason code by family, caller rules, what the step never does, one captured example answer per status; linked from docs/architecture/agent_delivery_workflows.md; docs/reference/skills-config-fields.md gains github_delivery. Tests: unit_tests/scripts/open_pr/contract/ (BO-4500c-1-i, -1-iii), extended review/test_bo4500c_1_ii_contract_file.py, unit_tests/reference/test_bo4500c_1_iv_shared_review_step_reference.py (page checked against the real parser, the contract file and answers from the built step). A 35-version wrong-version run found 6 test gaps, each closed with a test; 34 of 35 are caught, the last is equivalent. AC store: BO-4500c-1, -1-i, -1-ii, -1-iii, -1-iv done. BO-4500c-1-i's first scenario (creation exits 0 with no address) was removed by decision: BO-4500c-4-vi already governs that case. BO-4500c stays todo until BO-4500c-5 is built."
breaking: false
---

## Entry

The shared review step can no longer hang waiting for someone to type an answer. If gh or
git would ask a question, the call ends at once with a clear failed answer that quotes the
question. A gh or git process that hangs is stopped together with anything it started, and
one time limit covers the whole call. The branches the step refuses, its statuses and the
texts that mark a question now live in its contract file rather than in its code. A new
reference page tells anyone writing a route what to pass in, what comes back, and what to
do with each answer.
