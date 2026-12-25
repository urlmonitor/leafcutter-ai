---
title: "pr-reviewer and test-breaker run as standalone specialists"
date: "2026-12-25"
time: "21:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "The reviewer and the wrong-version preparer can now be started on their own through leafcutter agent run."
description: "Builds DK-700a-5 for pr-reviewer and test-breaker. Both use the same runner as the planning roles, need read access only and write their answer to decision.json."
breaking: false
---

## Entry

pr-reviewer takes a requirement id and a base ref. The runner takes the diff itself, from the merge base of the base and HEAD to the working tree, and refuses when the two have no common ancestor. Every finding must point to a line of that diff. A changed file outside the read roots, or one the deny rules protect, refuses the run.

test-breaker takes the items of the wrong-version writer's list step. Every name needs exactly one answer, each replacement passes the writer's own checks, and one bad entry refuses the whole reply. No test file is sent.

A standalone review has no sub-reviewers, no research agent and no second opinion, and it sees changed or named files only. The scripted provider judges and prepares nothing. A run publishes nothing when what it read changed while the answer was being produced.
