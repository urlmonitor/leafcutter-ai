---
title: "ADR-084 §9 node failure and restart; known issue for ACs left unlinked to their flow"
date: "2026-12-22"
time: "11:27"
type: manual
components:
  - build_orchestration
  - ac_driven_dev
summary: "Amends ADR-084 with §9, Node failure and restart: three handling modes, a typed NodeFailure record, the mode for each failure kind, leafcutter resume as the only restart verb with an exact graph_version, attempt folders with a completion marker, three new RunRecord fields instead of new statuses. Files KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow for the JS /plan-feature route."
description: "Docs only. ADR-084 gains an Amendment 2026-12-22 note and §9 (rules 9.1-9.10), accepted by BrainCandy on 2026-12-22; the runner prerequisites it needs are named as owned by the DK-700 runner ACs. The new known issue records that plan-feature.js hands the BA a flow and reconciles flow back-links only when the flow stage ran, so about 224 ACs are unlinked; it is not fixed in the frozen JS route and is fixed in the graph by ACD-2600d."
breaking: false
---

## Entry

**ADR-084 §9, Node failure and restart.** No node failure ends a run for good. Each failure is
recorded as a typed `NodeFailure` and handled by automatic retry (M1, only a retryable FAILED
result, limit from configuration, default 2), a failure gate where the person decides (M2), or a
restartable stop (M3). `leafcutter resume <run-id>` is the only restart verb, with no `--from`,
and it refuses unless the installed graph version matches the run's exactly. Each agent attempt
writes to its own folder with an atomic `result.json`, so a COMPLETED attempt is adopted on resume
instead of run again. `RunRecord` gains `route`, `graph_version` and `failure`; no new run status
is added. A used-up edit budget keeps the gate open instead of ending the run.

**Known issue KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow.** The JS
`/plan-feature` route passes the flow to the BA and runs flow reconciliation only when its flow
stage ran, and ignores the classifier's `decision` and `extends`. ACs derived from an existing
flow, or from a flow another stage wrote, get no `product_truth` link. Not fixed in the JS route
(ADR-086 §7.1); fixed in the graph by ACD-2600d. Backfill is a separate, unscheduled job.
