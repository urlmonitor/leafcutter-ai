---
title: "plan-feature delivers its authoring branch through the shared review step and reports undelivered whenever the answer is not opened or reused"
date: "2026-12-23"
time: "11:45"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
summary: "Builds BO-4500c-5-i. plan-feature's deliverAuthoringBranch no longer switches the GitHub account, pushes, or creates the review by its own recipe: it asks the pull-request agent once to write the composed title and description to files and deliver the branch through the shared review step open_pr.py, and reports delivered only when the step's answer is opened or reused."
description: "templates/workflows-js/plan-feature.js: deliverAuthoringBranch's prompt drops the hard-coded gh auth switch, push, heredoc description and inline REST fallback. It states the route line 'Dispatched by a route: the route's own gate has been passed.', gives the branch, the workspace and the composed texts, and asks for delivery through the shared review step with no command line (ADR-070 2.4; the pull-request agent runs the step since BO-4500c-5-v), relaying the answer unchanged with no retry. The reply is read strictly: delivered only on review_answer.status exactly opened or reused, whatever the agent's envelope says; refused, failed, any other status and an unreadable reply are not delivered, with status, reason_code and reason (or the envelope's message) in the warning. The base is no longer pinned to main; the step uses the repository's default branch. No shell-runner dispatch and no new shared block (ADR-086 7.1). Tests: unit_tests/workflows/test_bo4500c_5_i_plan_feature_delivery.py (the real function under the E2 runner; awkward workspace paths reach the prompt unchanged; the composed title and description, written to files, reach a review created by the real open_pr.py with a stand-in gh; no command line in the prompt) and test_bo4500c_5_i_route_delivery.py (the route's final report). The wrong-version run was not done: the session's safety layer flagged the prepared wrong versions and the runner declined them; an independent test review replaced it and its gaps were closed with tests. AC store: BO-4500c-5-i done; BO-4500c-5 stays todo."
breaking: false
---

## Entry

plan-feature now hands its finished branch to the shared review step instead of pushing and
opening the review itself. It no longer switches to a personal GitHub account, and it only
says the review was delivered when the step confirms one is open. Anything else is reported
as not delivered, with the step's reason.
