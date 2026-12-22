---
title: Keep standalone capabilities independently buildable in feature planning
date: "2026-12-20"
time: "19:08"
type: manual
components: 
  - ac_driven_dev
summary: Planning agents separate mandatory inputs from optional integrations and flag disputed dependencies for review.
description: "Fast-lane build of ACD-300b-4 (branch fast-lane/acd-300b-4). Built acceptance criteria: ACD-300b-4. Files modified: templates/agents/flow-author.md, templates/agents/product-owner.md, templates/agents/business-analyst.md, templates/agents/it-po.md."
breaking: false
---

## Entry

A user can ask for a standalone deliverable and evaluate it before later
integrations are built. The flow author describes the independent run and
failure. The product owner defines the smallest useful outcome. The BA traces
mandatory dependencies, including contracts that create build prerequisites.
IT PO returns scope errors through the existing caveat channel and leaves
disputed records unchanged.

The invoice example in `eval/standalone-planning/invoice.json` records four
installed-role probes. It includes a deliberately misplaced supplier-history
dependency. The example is an evaluation of those responses. No automatic
handback or new workflow gate is introduced.
