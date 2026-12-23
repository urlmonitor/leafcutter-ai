---
title: "plan-feature delivers its authoring branch through the shared review step and reports undelivered whenever the answer is not opened or reused"
date: "2026-12-23"
time: "11:45"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
summary: "Builds BO-4500c-5-i. plan-feature's deliverAuthoringBranch no longer switches the GitHub account, pushes, or creates the review by its own recipe: it asks the pull-request agent once to write the description file and run the shared review step open_pr.py, and reports delivered only when the step's answer is opened or reused."
description: "templates/workflows-js/plan-feature.js: deliverAuthoringBranch's prompt drops the hard-coded gh auth switch, push, heredoc description and inline REST fallback; it names the step with every path quoted (the step path included) and tells the agent to relay the answer unchanged and not retry. The reply is read strictly: delivered only on review_answer.status exactly opened or reused, whatever the agent's envelope says; refused, failed, any other status and an unreadable reply are not delivered, with status, reason_code and reason (or the envelope's message) in the warning. The base is no longer pinned to main; the step uses the repository's default branch. No shell-runner dispatch and no new shared block (ADR-086 7.1). Tests: unit_tests/workflows/test_bo4500c_5_i_plan_feature_delivery.py (the real function under the E2 runner, the dispatched command run against the real open_pr.py with a stand-in gh and awkward paths) and test_bo4500c_5_i_route_delivery.py (the route's final report). The wrong-version run was not done: the session's safety layer flagged the prepared wrong versions and the runner declined them; an independent test review replaced it and its gaps were closed with tests. AC store: BO-4500c-5-i done; BO-4500c-5 stays todo."
breaking: false
---

## Entry

plan-feature now hands its finished branch to the shared review step instead of pushing and
opening the review itself. It no longer switches to a personal GitHub account, and it only
says the review was delivered when the step confirms one is open. Anything else is reported
as not delivered, with the step's reason.
