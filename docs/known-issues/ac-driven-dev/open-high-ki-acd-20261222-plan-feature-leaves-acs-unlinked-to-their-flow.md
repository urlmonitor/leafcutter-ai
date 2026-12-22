---
title: "KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow — the JS /plan-feature route hands the BA a flow and reconciles its back-links only when the flow stage itself ran, so ACs derived from an existing flow, or from a flow written by another stage, get no product_truth link"
description: "high — plan-feature.js ignores the classifier's decision and extends fields (:2141), gives the BA the flow only when ptFlowProduced (:2478-2492), and sets that flag only at stage 'flow' (:2165, :2292). A flow written in the MOCK-DATA stage (DK-700a-5, 3ad070a2d..958f3f91d) never reached the BA, and runFlowReconciliation (:2615) dropped the BA's flow_backlinks for an existing flow (UXP-590, dab7c2ccc..e3d63a048). About 9 of 29 recent runs and about 224 ACs are unlinked; store-wide, 179 ACs cite a .flow.json in doc_links but have no product_truth. Not fixed in the JS route (ADR-086 §7.1 freeze); fixed in the graph by ACD-2600d."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - ac_driven_dev
related_docs:
  - docs/known-issues/ac-driven-dev.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/reference/plan-feature-workflow-rationale-helpers.md
---

# KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow — ACs derived from a flow get no product_truth link unless the flow stage ran in the same run

> Filed 2026-12-22. Index: [ac-driven-dev.md](../ac-driven-dev.md).

- **Severity:** high. The run reports success while the ACs it wrote are not linked to the flow
  they came from. Nothing on the run's result says the link is missing.
- **Status:** open. Not fixed in the JS route: E2 routes are frozen (ADR-086 §7.1). Fixed in the
  LangGraph plan-feature graph by ACD-2600d (branch `ac/plan-feature-langgraph-flow`). A backfill
  of the ACs that are already unlinked is a separate job and is not scheduled yet.
- **Occurrences:** about 9 of 29 recent `/plan-feature` runs (no-flow study, 2026-12-22), about
  224 ACs.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `templates/workflows-js/plan-feature.js` at `origin/main` `65c57796e`:
  - `:2141`: on `outcome=none` the run only logs and continues. `classifier.decision` and
    `classifier.extends` are read nowhere in the file, so "this request belongs to an existing
    flow" is dropped.
  - `:2113`, `:2165`, `:2292`: `ptFlowProduced` starts `false` and is set `true` only when the
    stage is `"flow"` (on a crash-resume skip and after the flow commit).
  - `:2478-2492`: the BA is told about the flow, asked to derive from its steps and asked for
    `flow_backlinks` only when `ptFlowProduced`.
  - `:2615`: `runFlowReconciliation`, which writes the flow-to-AC links, runs only when
    `ptFlowProduced`.

## Symptom

1. **Flow written by another stage.** On the DK-700a-5 run (`3ad070a2d..958f3f91d`) the
   MOCK-DATA stage wrote `standalone-build-pair.flow.json` (`3ad070a2d`). The flow stage did not
   run, so `ptFlowProduced` stayed `false`, the BA was never told about the flow, and no
   reconciliation ran.
2. **Existing flow.** On UXP-590 (`dab7c2ccc..e3d63a048`) all 8 ACs cite
   `generate-product-truth` with relationship `implements` in `doc_links`, but none has
   `product_truth`. The BA's `flow_backlinks` for that existing flow were dropped, because no
   flow stage ran in the run.
3. **Store-wide:** 179 ACs cite a `.flow.json` in `doc_links` and have no `product_truth`.

## Mechanism

The run treats "a flow is involved" as "the flow stage produced one in this run". The flag is the
only trigger for both the BA handoff and reconciliation, and only the flow stage sets it. A
request that should cite an existing flow, or one whose flow another stage wrote, is handled as
if no flow existed.

## Detection

An AC whose `doc_links` cite a `.flow.json` while its `product_truth` is empty. Or a run whose
journal shows a `.flow.json` committed by any stage other than `flow`, followed by a BA dispatch.

## Workaround

None in the JS route. Link the ACs by hand, or wait for the backfill job.

## Fix direction

In the graph (ACD-2600d): a lookup node collects candidate flows, `pt-classifier` sets
`flow_relation` (`none` / `cite` / `extend` / `create`), the BA gets the flow whenever one is in
the assignment, and reconciliation runs whenever any stage wrote a `.flow.json`. Backfill the
existing unlinked ACs as a separate one-off job.
