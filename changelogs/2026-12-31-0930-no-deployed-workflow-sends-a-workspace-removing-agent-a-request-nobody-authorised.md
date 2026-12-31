---
title: No deployed workflow sends a workspace-removing agent a request nobody authorised
date: "2026-12-31"
time: "09:30"
type: manual
components: 
  - build_orchestration
  - worktree_manager
summary: The quick fix and finalize stop sending steps to agents that can remove a workspace.
description: "Prepares BO-4300g-2-i. Files modified: templates/workflows-js/quick-fix.js, templates/workflows-js/finalize-feature.js, templates/workflows-js/_shared/workspace-answer.js."
breaking: false
---

## Entry

Six steps of the deployed workflows went to an agent that can remove a workspace without the caller having authorised it. Five quick-fix steps named no agent, so the engine gave them its general agent, which has every tool. They now go to agents that cannot remove a workspace: the guard check and the dirty-path snapshot to the status checker, the acceptance-criterion step to the business analyst, the mutation proof to the test runner, and the push-and-PR step to the pull-request agent. Finalize cleared its scratch copy by location with a `--force` the maker ignores; it now asks the maker to clear it by the name the run obtained it with (kind scratch and the same slug), with no location and no `--force`.
