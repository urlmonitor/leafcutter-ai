---
title: Craft-routing docs describe the corrected dispatch_plan refusal
date: "2026-12-23"
time: "0905"
type: manual
components: 
  - build_orchestration
summary: "The craft-routing how-to and the c3-042 sequence diagram now say dispatch_plan labels its refusal capability_gap or unresolvable_craft, with a remedy, as fixed by BO-3500a-1-iii."
description: "Removes the note that dispatch_plan reports unresolvable_craft for every off-roster craft, which stopped being true when PR #1570 merged. docs/how-to/see-which-craft-builds-each-requirement.md and docs/architecture/diagrams/c3-042-build-set-craft-routing-sequence.md now describe the registry lookup on the refusal path and the refusal's remedy field."
breaking: false
---

## Entry
