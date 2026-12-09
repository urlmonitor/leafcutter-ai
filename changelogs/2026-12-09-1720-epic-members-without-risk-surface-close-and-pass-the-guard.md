---
title: "Epic tickets generated from requirements without a risk surface can be closed and pass the frontmatter guard"
date: "2026-12-09"
time: "17:20"
type: manual
components:
  - ticket_creation_pipeline
summary: "goal_to_epic generated every member of a 39-ticket DIAGraph epic with 'pull-request: needed' and without risk_surface. The build then refused to close the members, and the frontmatter guard flagged every edit. The generator took its legacy path whenever a requirement named no risk surface, and that path ignored the epic_member location goal_to_epic declares. That path now records the declared location's deferred phases as excluded. A ticket also always records a risk surface: the requirement's own, or the documented default 'internal', announced on stderr."
description: "TKT-600b-1-iii (new): scripts/ac_store/_gtfa_agents_map.py _legacy_with_declared_deferral; test unit_tests/ac_store/test_tkt_600b_1_iii.py. TKT-600a-5 (new): scripts/ac_store/_gtfa_frontmatter.py _risk_surface_for_ticket, _gtfa_constants._DEFAULT_RISK_SURFACE; test unit_tests/ac_store/test_tkt_600a_5.py. Replayed with DIAGraph's generator on EXP-200a-1: pull-request needed -> not_needed, risk_surface absent -> internal."
commits:
breaking: false
---

## Entry

Tickets generated for an epic from requirements that did not state a risk surface asked for
their own pull request and lacked a field the ticket checks require. A person had to correct
all of them before the epic could be built. Generated epic tickets now leave the pull request
to the epic, and every generated ticket states a risk surface. When the requirement gives none,
the generator says which requirement it was and that the default was used.
