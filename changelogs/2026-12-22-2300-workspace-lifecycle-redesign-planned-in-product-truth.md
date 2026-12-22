---
title: "Product truth: the workspace lifecycle redesign is planned as spec flows"
date: "2026-12-22"
time: "23:00"
type: manual
components:
  - build_orchestration
summary: "Three planned flows (finalize-feature v3, workspace-lifecycle v2, workspace-in-workflows v1), a workspaces mock dataset, 20 schemas and 13 known issues describe how workspaces should be made, used and cleared. All flows are realization: spec, so nothing here is built behaviour yet."
description: "docs/product-truth gains the three spec flows, the workspaces mock data and its schemas; index.json is regenerated. The finalize-feature flow moves from built v2 to the planned v3 draft. One known issue (remove trusts a stale hub branch ref) moves to resolved after #1559; three stay open, annotated as partly fixed."
breaking: false
---

## Entry

The redesigned workspace lifecycle is now written down in the product-truth store, ahead of
ACs and code:

- `finalize-feature` v3, `workspace-lifecycle` v2 and `workspace-in-workflows` v1, all
  `realization: spec`. The finalize flow was `built` v2 on main; it now describes the planned
  v3 and is a draft.
- A `workspaces` mock dataset and the schemas its records use.
- 13 known issues under `docs/known-issues/build-orchestration/`. One is resolved by #1559
  (the maker's remove now prunes stale remote refs); three are partly fixed by #1559 and stay
  open.
