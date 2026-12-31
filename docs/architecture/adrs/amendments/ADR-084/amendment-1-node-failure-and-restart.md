---
title: "ADR-084 Amendment 1 — Node failure and restart"
description: "Full text of Amendment 1 (2026-12-22) to ADR-084. It is part of ADR-084, not a separate ADR. It adds §9: no node failure ends a run for good; every failure is a typed NodeFailure handled by automatic retry, a failure gate or a restartable stop; a WAITING result that names a routable addressee opens a gate and its answer continues the same specialist run; leafcutter resume is the only restart verb and refuses by name, changing nothing, when the run's route fingerprint differs from the installed graph's."
type: "adr"
status: "active"
created: "2026-12-22"
last_updated: "2026-12-25"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - decision_kernel
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
related_code:
  - kernel/contracts/capability.py
  - kernel/contracts/work.py
  - kernel/persistence/base.py
  - kernel/standalone_agent/errors.py
  - kernel/standalone_agent/runner.py
---

# ADR-084 Amendment 1 — 2026-12-22 — Node failure and restart

> This is the full text of an amendment to
> [ADR-084: LangGraph Is Leafcutter's Orchestration Runtime](../../ADR-084-langgraph-is-the-orchestration-runtime.md).
> It is part of ADR-084, not a separate ADR, and has no ADR number of its own. It adds §9 to
> ADR-084. ADR-084 §9 points here, and rules 9.1–9.10 below are cited as ADR-084 §9.x.
> [Amendment 3](amendment-3-input-and-send-back.md) (2026-12-25) changes §9.3, §9.4 and §9.6; its A3.1
> has the wording in force.

| Field | Value |
|---|---|
| Amends | Adds §9 (rules 9.1–9.10) to ADR-084. It builds on ADR-084 §1.4, §2.5, §4 and §5 and on ADR-083 §3. |
| Status | Accepted (failure model accepted by BrainCandy on 2026-12-22; the WAITING rule in 9.3 and the route fingerprint in 9.5 and 9.7 decided by BrainCandy on 2026-12-22) |
| Date | 2026-12-22 |
| Deciders | BrainCandy |
| Driven by | Planning the plan-feature graph ([ADR-086](../../ADR-086-moving-every-route-onto-langgraph.md)): BrainCandy asked for a named failure with its own handling per kind, and for a person to be able to restart a run. |
| Supersedes this ADR? | No. ADR-084's decisions all stand. |

## Context

ADR-084 says that graphs own retries (§1.4, §2.5). It does not say what happens when a node fails for
a reason a retry cannot fix, or how a stopped run is started again. ADR-083 §3 gives the five result
statuses (`completed`, `waiting`, `partial`, `blocked`, `failed`), requires them to be routed
distinctly, and allows an automatic retry only for a FAILED result with explicit retry permission.
A WAITING result carries `requests` and `continuation_state` (ADR-083 Context), and a
`Continuation` resumes the owning capability with `resume_reason` `interaction_answered`,
`children_done` or `retry` (`kernel/contracts/work.py:86-93`).

Two run semantics needed a decision of their own:

- **A WAITING result is usually not a failure.** A specialist that asks a person a question, or hands
  part of the work to another role, is doing its job. Treating every WAITING as a failure would send
  ordinary questions to the failure gate and end the specialist's run.
- **"Changed graph" needs a definition.** An exact graph version changes with every edit, including a
  prompt-only edit that leaves the route as it was. Refusing every such resume would strand runs for
  no reason.

## Decision

### 9. Node failure and restart *(planned)*

This section builds on ADR-083 §3 and on ADR-084 §2.5: the five result statuses are routed
distinctly, BLOCKED names its prerequisite, only a FAILED result with explicit retry permission is
retried automatically, and retries use `attempt`, `input_fingerprint` and `Continuation`.

9.1 No node failure MUST end a run for good. Every failure MUST be handled in exactly one of three
modes:

- **M1, automatic retry.** Only for a FAILED result with `retryable=true`, up to the retry limit
  (9.9). When the limit is used up, the failure MUST move to M2.
- **M2, failure gate.** A gate node (ADR-084 §4) lets the person decide: `retry`, `redraft`,
  `accept_partial` or `cancel`. The gate MUST offer only the answers 9.3 allows for the kind.
- **M3, restartable stop.** The run stops with status `failed` and `restartable=true`. The person
  fixes the environment, configuration or install, then runs `leafcutter resume <run-id>`.

9.2 Every failure MUST be recorded as one typed `NodeFailure` with the fields `node`, `kind`,
`code`, `attempt`, `input_fingerprint`, `handling`, `restartable`, `remedy`, `artifact_paths`,
`step_answer` and `provider`. Edges MUST branch on its typed fields (ADR-084 §1.4), never on error
text.

9.3 The mode MUST follow from the failure kind:

| Result or failure | Handling |
|---|---|
| FAILED result, `retryable=true` | M1, then M2 once the retries run out |
| FAILED result, not retryable | M2 |
| PARTIAL result | M2, offering `accept_partial` |
| WAITING result that names a routable addressee: a question for a person, or a handback to another role | Not a failure: a gate opens, and its answer continues the same specialist run |
| WAITING result with no routable addressee | M2, offering only `redraft` or `cancel` |
| Admission `prerequisite_missing` | M2 |
| Output rejected for its content | M2, after one automatic redraft |
| Commit `hook_failed` | M2 |
| Rule check still failing after its redraft | M2 |
| Admission `role_unavailable`, `assignment_invalid` or `limit_exceeded` | M3 |
| Provider unavailable | M3, with no automatic retry and no fallback (ADR-084 §2.2); the person may switch provider in configuration |
| BLOCKED result | M3, naming its prerequisite |
| Commit `refused` (any `step_*` or `policy_*` code) | M3 |
| Unparseable or error answer from the worktree, approve, open-PR or rule-check step | M3 |
| Crash during a call: status `running` while the run lock is free | Resume re-runs the node (9.6) |

A WAITING result's addressee is routable when the graph can deliver each of its `requests`: a
request for a person goes to a gate (ADR-084 §4), and a handback goes to a role in the installed role
catalog. Such a result records no `NodeFailure`. Once the gate is answered, or the other role's work
is done, the graph MUST invoke the same role again with a `Continuation` that carries the WAITING
result's `continuation_state`, with `resume_reason` `interaction_answered` or `children_done`. This
continuation is not a retry and does not count toward the retry limit (9.9). A WAITING result
whose requests the graph cannot deliver is a failure and goes to M2.

9.4 `leafcutter resume <run-id>` MUST be the only restart verb. It MUST NOT take `--from <step>` or
any other way to choose where to restart; it continues from the checkpoint (ADR-084 §5.3). Resume MUST
run `worktree ensure` again before any node. Before resuming, the person MAY change provider, model
tier, limits or environment, and MUST NOT change graph state.

9.5 A run MUST record the `route_fingerprint` of the graph it started on. The route fingerprint is a
hash over the graph's nodes, each node's kind (agent node, step node or gate node; ADR-084 §2–§4) and
the edges between them. Prompts and other node content MUST NOT enter it, so a prompt-only edit does
not change the route fingerprint. Resume MUST continue a run only when the installed graph's route
fingerprint equals the recorded one. When it differs, the run cannot continue: resume MUST refuse by
name, giving the recorded and the installed fingerprint, before `worktree ensure` (9.4) and before
any node. The refusal MUST change nothing: no checkpoint, run record, attempt folder or workspace is
written, so the run continues once a graph with the recorded route fingerprint is installed.

9.6 Each agent-node attempt MUST write into its own folder `<stage>/attempt-<n>/` under the run
directory (ADR-084 §5.2) and MUST finish by writing `result.json` there atomically, as the completion
marker. The attempt number MUST be read from disk. On resume, an attempt whose `result.json` holds a
COMPLETED result MUST be adopted without running the agent again. An attempt without a marker MUST
be run again as the next attempt.

9.7 The run record (`run.json`, `RunRecord` in `kernel/persistence/base.py:52`) MUST gain the
fields `route`, `route_fingerprint` and `failure` (the open `NodeFailure`, or none). A new
`RunStatus` value MUST NOT be added: a restartable stop is status `failed` with
`failure.restartable=true`, and it is not terminal.

9.8 When a gate's edit budget is used up, the gate MUST stay open and offer `approve`, `redraft`
and `cancel`. It MUST NOT end the run. This deliberately differs from the JS route, which aborts.

9.9 The M1 retry limit MUST be read from one configuration key, default 2. Graph code MUST NOT
hard-code it.

9.10 These runner prerequisites are owned by the runner ACs (DK-700), not by this amendment: stable
error codes on the three runner error types (`AdmissionError`, `ProviderUnavailableError`,
`OutputRejectedError`, `kernel/standalone_agent/errors.py`); `run_assignment()` returning typed
results other than COMPLETED, and publishing PARTIAL batches; `build_invocation` taking `attempt` and
`continuation`; and the runner's output folder allowed under the run directory (9.6).

## Consequences

### Positive

- A failed node never loses the run: the person decides at a gate, or fixes the cause and resumes.
- A specialist can ask a person or hand work to another role without leaving its run, and the
  answer costs no extra attempt.
- Editing a prompt does not strand runs that are paused or stopped.

### Negative

- The route fingerprint has to be computed the same way by the run that records it and by the
  resume that checks it. A change to how it is computed makes every recorded run refuse.
- A prompt edit between attempts means a resumed run may finish under a different prompt than it
  started with.

## Alternatives

- **Exact `graph_version` on resume.** This was the first draft of 9.5. Rejected on 2026-12-22: any
  edit, including a prompt-only one, would refuse every paused or stopped run, although the route the
  run is on has not changed.
- **Every WAITING result goes to the failure gate.** This was the first draft of 9.3. Rejected on
  2026-12-22: a question for a person or a handback to another role is ordinary work, and sending it
  to M2 would end the specialist's run instead of continuing it.

## References

- [ADR-084](../../ADR-084-langgraph-is-the-orchestration-runtime.md) §1.4, §2.2, §2.5, §4, §5.2,
  §5.3: the rules this amendment builds on.
- [ADR-083](../../ADR-083-standalone-agent-execution-and-context.md) §3: result statuses, retries and
  `Continuation`.
- [ADR-085](../../ADR-085-atlas-controls-runs.md): how a person answers a gate.
- [ADR-086](../../ADR-086-moving-every-route-onto-langgraph.md): the route moves that use §9.
