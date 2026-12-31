---
title: "The product owner's first draft in a planning run passes its check"
date: "2026-12-29"
time: "20:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A product owner that answers as its role text shows is no longer refused for empty fields, and it is told that its step writes only goals and features."
description: "The check of new drafts accepts empty delivers_to and expects_from, the product-owner's step carries a note on its levels, and the records shown in its role text pass the check (DK-900d-1-v)."
breaking: false
---

## Entry

A real planning run stopped at its first product-owner step: the answer followed the role text and the check refused it.

- A new draft may hold `delivers_to` and `expects_from` when they are empty (`null`). With any value it is refused as before.
- The product owner is told with the step that it writes only goal and feature records (L0 and L1), also when the request asks for a number of requirements. The detailed requirements are the business analyst's later step.
- It is also told what this step of a run can take, so that the draft reaches the person's gate: at most one feature (further ones are named in its anomalies), `covered_by` naming only records of the same answer, no `documentation_triggers`, and priority `medium`. The older plan-feature route keeps the role text's rules.
- The six example records in the product owner's role text now pass the check: they show `status: active`, `readiness: draft`, `priority: medium` and a `components` list.
- To get the new role text, an existing install has to be built again.
