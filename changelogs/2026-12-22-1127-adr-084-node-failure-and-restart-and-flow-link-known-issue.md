---
title: "ADR-084 Amendment 1, node failure and restart; known issue for ACs left unlinked to their flow"
date: "2026-12-22"
time: "11:27"
type: manual
components:
  - build_orchestration
  - ac_driven_dev
summary: "Amends ADR-084 with Amendment 1, which adds §9, Node failure and restart: three handling modes, a typed NodeFailure record, the handling for each result or failure kind, a WAITING result with a routable addressee continuing the same specialist run, leafcutter resume as the only restart verb refused by name when the route fingerprint differs, attempt folders with a completion marker, three new RunRecord fields instead of new statuses. Files KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow for the JS /plan-feature route."
description: "Docs only. ADR-084 gains Amendment 1 (2026-12-22, accepted by BrainCandy): an Amended row in its Status table, a §9 pointer in its Decision, and the full text of rules 9.1-9.10 in docs/architecture/adrs/amendments/ADR-084/amendment-1-node-failure-and-restart.md; the runner prerequisites it needs are named as owned by the DK-700 runner ACs. The new known issue records that plan-feature.js hands the BA a flow and reconciles flow back-links only when the flow stage ran, so about 224 ACs are unlinked; it is not fixed in the frozen JS route and is fixed in the graph by ACD-2600d."
breaking: false
---

## Entry

**ADR-084 Amendment 1, Node failure and restart.** ADR-084 gains Amendment 1 in the repo's
amendment form: an Amended row in the Status table, a short §9 in the Decision, and the full text
in `docs/architecture/adrs/amendments/ADR-084/amendment-1-node-failure-and-restart.md`. Rules
9.1-9.10: no node failure ends a run for good. Each failure is recorded as a typed `NodeFailure`
and handled by automatic retry (M1, only a retryable FAILED result, limit from configuration,
default 2), a failure gate where the person decides (M2), or a restartable stop (M3). PARTIAL
results and commit `hook_failed` go to M2; admission `limit_exceeded` goes to M3. A WAITING result
that names a routable addressee (a question for a person, or a handback to another role) is not a
failure: a gate opens and the answer continues the same specialist run, without counting as a
retry. Only a WAITING result with no routable addressee goes to M2. `leafcutter resume <run-id>` is
the only restart verb, with no `--from`. A run records the route fingerprint of its graph (a hash
over nodes, node kinds and edges, so a prompt-only edit does not change it), and resume refuses by
name, changing nothing, when the installed graph's route fingerprint differs. Each agent attempt
writes to its own folder with an atomic `result.json`, so a COMPLETED attempt is adopted on resume
instead of run again. `RunRecord` gains `route`, `route_fingerprint` and `failure`; no new run
status is added. A used-up edit budget keeps the gate open instead of ending the run.

**Known issue KI-ACD-20261222-plan-feature-leaves-acs-unlinked-to-their-flow.** The JS
`/plan-feature` route passes the flow to the BA and runs flow reconciliation only when its flow
stage ran, and ignores the classifier's `decision` and `extends`. ACs derived from an existing
flow, or from a flow another stage wrote, get no `product_truth` link. Not fixed in the JS route
(ADR-086 §7.1); fixed in the graph by ACD-2600d. Backfill is a separate, unscheduled job.
