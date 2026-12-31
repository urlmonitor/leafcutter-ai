---
title: "ACs: DK-900 and DK-1000 follow ADR-084's node failure and restart rules"
date: "2026-12-22"
time: "20:00"
type: manual
components:
  - decision_kernel
summary: "Updates the approved DK-900 (token-efficient execution on LangGraph) and DK-1000 (answers stay yours) ACs so that every failure rule matches ADR-084 Amendment 1 (no failure ends a run for good; M2/M3 gates; refusals change nothing; attempt folders; resume re-runs worktree ensure). Requirements only; no behaviour change yet."
description: "Amends 43 DK-900/DK-1000 records (DK-900a, b, d, e, f, g and DK-1000a-1, c-1-i, c-2), moves every DK-900/DK-1000 record to roadmap phase phase_langgraph_migration, and corrects ADR-084 Amendment 2's statement of ADR-083's status."
commits:
breaking: false
---

## Entry

DK-900 and DK-1000 were written before ADR-084 Amendment 1 ("Node failure and restart",
rules 9.1–9.10) landed, and several of their records contradicted it. A builder following them
would have built runs that end for good on a hook failure, a partial result or an exceeded
allowance. Every changed record carries an amended_by entry naming the rule.

- **Failures never end a run (§9.1, §9.3).** hook_failed and PARTIAL open the M2 failure gate
  (PARTIAL offers accept_partial); refused and limit_exceeded are M3 restartable stops; a failed red
  gate gets one automatic redraft, then M2. Route graphs never write `blocked` or `partial`
  (DK-900b-1, b-1-ii, b-2-i, b-3-i, d-2-iii, d-3, e-2).
- **Stale refusals change nothing (§9.5).** A route or assignment fingerprint mismatch is refused by
  name before worktree ensure and any node runs, and writes nothing: the pause record stays open and
  the run stays waiting (DK-900a-1, a-3, a-3-i, g-3, g-3-i).
- **Failure facts on the RunRecord (§9.7).** route, route_fingerprint and failure live on the
  RunRecord; a restartable stop is failed with failure.restartable, with no new RunStatus.
- **Attempt folders and resume (§9.4, §9.6).** Step results go to `<stage>/attempt-<n>/result.json`;
  resume checks the fingerprint, re-runs worktree ensure, then the node. DK-900d-2-ii's disk-scan
  restart is gone. DK-900f-2 keeps the word "continue", mapped to §9.4.
- **Configurable limits.** Graph-node retries use `limits.max_node_retries` (default 2), separate from
  the scheduler's `limits.max_retries`. Rule-check repair rounds use `limits.max_rule_check_repairs`
  (default 1; 0 means none). When the edit budget is used up, the gate stays open (§9.8).
- **User decisions (BrainCandy, 2026-12-22).**
  - nothing_to_commit is not a failure, and the run carries on.
  - DK-900d stays as the walking skeleton: it builds `kernel/graphs/plan_feature.py` first, and
    ACD-2600 extends that file afterwards.
  - Atlas signs channel proofs through the fixed Python helper `kernel/interaction/channel_proof_cli.py`
    (built by BO-4600b-1) and does not re-implement the HMAC (DK-900f-1, DK-900g-1).
- **DK-1000c-2.** `leafcutter answer` resumes kernel runs in a detached worker.
- **DK-900b.** Adds ADR-086 §5.1's stage A roles and §7.3's commit set as it_requirements. The
  criteria that clash with them are listed for the BA.
- **Housekeeping.**
  - All DK-900 and DK-1000 records move to phase_langgraph_migration.
  - test_spec names `test_dk_800*` become `test_dk_900*`.
  - DK-900.yaml's identifier note is corrected.
  - Amendment 2 no longer calls ADR-083 Proposed.
