---
title: "The review step's reference page and sequence diagram match the step as built"
date: "2026-12-23"
time: "16:00"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
  - documentation_system
summary: "Reviews docs/reference/shared-review-step.md (BO-4500c-1-iv) and the one-call sequence diagram c3-041 (BO-4500c-4-vii) against templates/scripts/open_pr.py, open_pr_session.py, open_pr_review.py, open_pr_config.py and config/open_pr_step.json, and corrects every statement that differed from the code. The diagram now draws step_awaited_input, which it had said no path produces."
description: "docs/reference/shared-review-step.md: cleared token variables are removed from every git, gh and ssh child, not only gh; prompting is off through closed stdin, GIT_TERMINAL_PROMPT=0 and GH_PROMPT_DISABLED=1; step_awaited_input needs a failed call whose output holds an awaited_input_markers entry (case ignored), with the six markers listed; one deadline covers the whole call and kills a running command's process group; step_gh_output_unreadable applies only to the default-branch gh read (review look-ups end step_probe_failed); step_default_branch_unreadable, step_probe_failed, step_unconfirmed, step_config_unreadable (a missing install configuration means no account, not an error), step_repo_unresolved (origin must parse even with a configured repository), step_git_unavailable, policy_protected_branch and policy_nothing_to_deliver (the known gap: the branch is pushed before it is refused) reworded to the code; step_create_failed and step_rest_fallback_failed note the one further look that reuses a review opened meanwhile; base on reused is the existing review's base; a missing --workspace is refused policy_workspace_invalid; the one-JSON-object rule notes the crash-before-answer exception; statuses and awaited_input_markers added to the contract values. The four example answers are unchanged and were re-captured from the built step and found identical. docs/architecture/diagrams/c3-041-shared-review-step-one-call-sequence.md: steps renumbered to BO-4500c-4's notes (2 is the target repository); a note for closed stdin, removed tokens, both prompt switches and the one deadline; step_awaited_input drawn as an any-step exit; step_timed_out, step_gh_output_unreadable, the reused review's base and the nothing-to-deliver gap stated on their edges; the notes-versus-built table rewritten."
breaking: false
---

## Entry

The shared review step's reference page and its sequence diagram were checked line by line
against the step as built, and every statement that differed from the code was corrected.
The most visible fix: the diagram used to say the step can never end because a command asked
for input, which has not been true since the last build round. It now shows that exit and
when it applies. The reference page now says exactly which failures each reason code covers,
so a route author can tell from the code alone what went wrong and what to do next.
