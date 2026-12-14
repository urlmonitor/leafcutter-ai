---
title: "An agent handing work onward is told to sign off completely"
date: "2026-12-14"
time: "15:30"
type: manual
components:
  - agent_registry
summary: "python-coder and test-writer each carry sections that tell the agent to hand work to a sibling with (status: handoff). Those sections described the handoff only as swapping one status tag for another, so on 2026-09-14 python-coder set its frontmatter to signed_off but left its own Sign-offs checklist line unchecked, and the completion write refused the ticket. Every such section now states that the full three-place sign-off still applies and names the one thing a handoff relaxes: the receiving agent's own task section."
description: "AR-200a-2 (new, done): templates/agents/python-coder.md (Test Delegation, Contract-Shrinkage Guard); templates/agents/test-writer.md (Rule 2, Rule 4, Existing-Test Sweep step 4). AR-200a covered_by gains AR-200a-2. Test unit_tests/commit_guardian/test_handoff_signoff_completeness.py. Re-landed from PR #812."
commits:
breaking: false
---

## Entry

When an agent passed work to another agent, its instructions made the handoff sound like a
lighter way to finish. One agent took that literally: it marked itself finished in one part
of the ticket's record and left another part unticked, and the build refused to close the
ticket. Every handoff instruction now says the agent still records its own finish in full,
and says exactly what the handoff leaves open: the next agent's own task list.
