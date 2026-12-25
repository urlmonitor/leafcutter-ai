---
title: "ADR-085 Amendment 1 — A person can pause and resume a run, and archive a finished one"
description: "Full text of Amendment 1 (2026-12-22, Accepted) to ADR-085. It is part of ADR-085, not a separate ADR. A person can pause a running graph run, which stops before its next node and never mid-node, and resume it later through leafcutter resume; a paused run is shown as waiting for a person with a paused marker, not as a seventh state, and keeps its workspace. A person can archive a finished run, which hides it from default lists through a flag the runner writes in the run record; nothing is deleted. Pause, resume of a paused run and archive are person gates, and Atlas still writes no run file."
type: "adr"
status: "active"
created: "2026-12-22"
last_updated: "2026-12-25"
deciders:
  - BrainCandy
components:
  - atlas_frontend
  - decision_kernel
  - build_orchestration
  - worktree_manager
related_docs:
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/amendments/ADR-084/amendment-1-node-failure-and-restart.md
  - docs/architecture/adrs/amendments/ADR-084/amendment-2-derived-graph-index-and-checkpointer-port.md
  - docs/architecture/adrs/ADR-060-source-of-truth-and-approval-authority.md
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900e-2.yaml
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900f-2.yaml
  - docs/acceptance-criteria/build-orchestration/BO-4600-answer-any-run/BO-4600b-2.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100c-5.yaml
related_code:
  - kernel/contracts/enums.py
  - kernel/persistence/base.py
  - kernel/persistence/run_store.py
  - kernel/persistence/memory.py
  - templates/scripts/worktree.py
---

# ADR-085 Amendment 1 — 2026-12-22 — A person can pause and resume a run, and archive a finished one

> This is the full text of an amendment to
> [ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs](../../ADR-085-atlas-controls-runs.md).
> It is part of ADR-085, not a separate ADR, and has no ADR number of its own. It adds §6 (pause
> and resume) and §7 (archive) to ADR-085 and widens §1.2, §3.1 and §4.2 as A1.8 states. Rules
> below are cited as ADR-085 §6.x and §7.x.
> [Amendment 2](amendment-2-input-and-send-back.md) (2026-12-25) widens §1.2, §3.5, §4.2 and §5.1 further
> than A1.8; its A2.1 has the lists in force.

| Field | Value |
|---|---|
| Amends | Adds §6 (rules 6.1–6.8) and §7 (rules 7.1–7.6) to ADR-085. Widens §1.2, §3.1, §3.5, §4.2, §5.1 and §5.2 (see A1.8). Builds on ADR-084 §5.3, §9.4, §9.5 and §9.7. |
| Status | Accepted (BrainCandy, 2026-12-22): Atlas can pause and resume a run and archive (not delete) a finished one, with the mechanics below. |
| Date | 2026-12-22 |
| Deciders | BrainCandy |
| Driven by | The Atlas work dashboard (human-work-hub): BrainCandy asked to pause a run and resume it later, and to remove a finished run from view as an archive, not a real delete. |
| Supersedes this ADR? | No. ADR-085's decisions all stand, with the widenings in A1.8. |

Everything here is **planned**. No pause or archive code exists today.

## Context

**What the person asked for (2026-12-22).** From Atlas the person wants to (1) pause a run and later
resume it, and (2) remove a finished run from view. Removal is an archive that hides the run, not a
real delete.

**Today's rules leave no room for either.**

- **Write surface.** ADR-085 §4.2 limits Atlas's writes to start, answer, cancel and continue. §1.2
  lists the same four actions.
- **Atlas writes no run file.** Every answer enters through the runner's command and the ledger's
  `submit_interaction`. Atlas "MUST NOT write a ledger entry, a checkpoint or a run file itself"
  (ADR-085 §2.2, §1.4).
- **Six states.** DK-900e-2 allows exactly six run states: running, waiting for a person, waiting
  for a host node, completed, failed, cancelled. Its mapping file `kernel/graphs/run_states.json`
  folds all eight `RunStatus` values onto them (`kernel/contracts/enums.py:74-84`). By BrainCandy's
  decision of 2026-12-21, `blocked` is shown as failed with a reason code, "never as a seventh
  state". DK-900e-2-ii adds `unreadable` as a list marker, "not a seventh run state".
  [ADR-084 Amendment 1](../ADR-084/amendment-1-node-failure-and-restart.md) §9.7 says "a new
  `RunStatus` value MUST NOT be added": a restartable stop is `failed` with
  `failure.restartable=true`.
- **One restart verb.** `leafcutter resume <run-id>` is the only restart verb. It continues from
  the checkpoint, runs `worktree ensure` again first, and refuses, changing nothing, when the route
  fingerprint differs (ADR-084 §9.4, §9.5).
- **Continue needs no person.** ADR-085 §5.1: "Start and continue carry no decision, so they MUST
  NOT require a person channel." DK-900f-2 lets an agent session continue a run whose record says
  running while its run lock is free (`process_alive false`, `can_continue true`).
- **Cancel is final.** A cancel is a person gate (ADR-085 §3.1; DK-900f-1-iv). A cancelled run
  refuses every later answer with `cancelled_or_superseded` (DK-900f-5).
- **Runs outlive workspaces, and nothing is deleted.** A run outlives its workspace and resume
  loads state only from the checkpoint (ADR-084 §5.3). The checkpointer and run-store files are
  the only canonical run state, and the Neo4j index is derived (ADR-084 Amendment 2 A2.1, A2.3). An
  accepted cancel "never deletes the run directory" (DK-900f-1-iv, after ACD-2100c-5: "Work is
  thrown away only when the person chooses to throw it away").
- **Paused runs keep their workspace.** The workspace lifecycle flow on branch
  `ac/workspace-lifecycle-redesign` (`workspace-lifecycle.flow.json` v2, not yet on main) says so.
  Its `prove-safe` step lists "which programs or paused runs hold the workspace" under
  `check_answer.paused_runs`. Its `decide-clearing` step "always keeps a workspace a paused run
  holds" with `kept_reason paused-run`. A resumed run no longer holds it.
  `workspace-in-workflows.flow.json` step `plan-paused` repeats the rule for plan-feature. Each
  `paused_runs` entry requires `workflow`, `run_id`, `gate_id` and `paused_at`.

**Why each rule matters here.**

- **Pause by killing the process.** A pause made by stopping the process would let any agent
  session continue the run under ADR-085 §5.1 and DK-900f-2, which overrides the person. It would
  also throw away the model call in flight (ADR-084 §9.6).
- **Pause by cancelling.** Cancel ends the run for good.
- **Archive in Atlas.** An archive that Atlas stored itself would break §2.2. It would also give
  Atlas a different run list from the terminal and agents, which breaks DK-900e-2 ("all three
  receive the same three runs").
- **Real delete.** A delete would break ADR-084 §5.3, A2.1 and ACD-2100c-5.

## Decision

### 6. A person can pause a running run and resume it later *(planned)*

6.1 **Pause takes effect only between nodes.** A person MUST be able to ask for a pause of a run
whose state is running. The run MUST stop at its next node boundary: after the current node's
checkpoint is saved and before the next node, including a gate node, starts. A pause MUST NOT
stop a node in the middle. An agent node in flight finishes its attempt and writes `result.json`
(ADR-084 §9.6) before the run stops. Until the run stops, its status MUST carry the marker
`pausing`. When no live worker holds the run lock, the pause MUST take effect at once.

6.2 **What can be paused.** A run that is waiting for a person, waiting for a host node or in a
terminal state MUST NOT be paused. It takes no step, so a pause would change nothing. The pause
MUST be refused with the stable reason code `not_running`, and nothing is written. A failed run
with `failure.restartable=true` is also refused with `not_running`. If the run ends (completed,
failed or cancelled) before it reaches a node boundary, the pause request MUST lapse and be
recorded as lapsed in the run's events.

6.3 **Paused is a marker, not a seventh state.** A paused run MUST be recorded with `RunStatus`
`waiting_human` and a new optional `pause` field on `RunRecord`. The field holds the pause id, the
channel, the time and the node the run will resume at. The run MUST be shown as **waiting for a
person** with the marker `paused`. No new `RunStatus` value and no seventh shown state MUST be
added. This follows ADR-084 §9.7 and the 2026-12-21 decision on `blocked`. The mapping MUST live in
`kernel/graphs/run_states.json` with the other mappings. A paused run's status MUST name the pause
and where to resume it in place of a pending question.

6.4 **Only a person pauses and resumes a paused run.** Pause and resume of a paused run are person
gates (ADR-085 §3.1). Each MUST arrive through a verified person channel, `atlas` or `terminal`,
with a channel proof (ADR-085 §3.4). For a pause the proof's `interaction_id` slot holds
`pause:<run_id>`. For a resume it holds `resume:<pause id>`. A request without a valid proof MUST
be refused with `channel_unverified`, and nothing is written. The verified channel and the time
MUST be recorded for both actions.

6.5 **Resume is `leafcutter resume`.** A paused run MUST be resumed only through
`leafcutter resume <run-id>`. ADR-084 §9.4 stays the only restart verb, and no `unpause` verb is
added. Atlas's resume action MUST call that command with a fixed argument list and its proof
(ADR-085 §1.4). When the run carries an open pause, resume MUST do these steps in this order:

1. verify the person channel (6.4);
2. check the route fingerprint (ADR-084 §9.5). A refusal leaves the pause in place and changes
   nothing;
3. record the resume and clear the pause;
4. run `worktree ensure` (ADR-084 §9.4);
5. continue from the checkpoint at the recorded node.

A run without an open pause keeps ADR-085 §5.1: continuing it needs no person channel.

6.6 **A paused run cannot be continued by someone else.** The DK-900f-2 continue path MUST refuse
a run that carries an open pause unless the request carries a verified person channel. The
refusal code is `channel_unverified`, and the detail names the open pause. A paused run's status
MUST report `can_continue false` and `resumable_by_person true`.

6.7 **A paused run keeps its workspace.** While a pause is open, the workspace maker's check MUST
list the run under `paused_runs`. Clearing MUST then keep the workspace with
`kept_reason paused-run`, for every clearer, as the workspace lifecycle flow already decides for
gate pauses. The entry fills these fields:

- `workflow`: the route;
- `run_id`;
- `gate_id`: the node the run will resume at;
- `paused_at`;
- `pause_kind`: a new optional field, `person` here and `gate` for a gate pause.

To make this listable, the run record MUST name the workspace branch that the run's `ensure` answer
returned. The runner writes that field, never Atlas. Once the run is resumed, its earlier pause no
longer holds the workspace. ADR-084 §5.3 stands: if the workspace is lost anyway, resume's
`worktree ensure` makes it again and the run continues from its checkpoint.

6.8 **Cancel still works on a paused run.** A person's cancel of a paused run through a person
channel MUST be accepted, as today. Cancel stays final and is not a pause.

### 7. A person can archive a finished run; nothing is deleted *(planned)*

7.1 **Only finished runs.** A person MUST be able to archive a run whose state is completed,
cancelled, or failed with no `failure.restartable=true`. Any other run MUST be refused with the
stable reason code `not_finished`, and nothing is written. To archive an abandoned restartable
run, the person cancels it first. An `unreadable` run (DK-900e-2-ii) MUST be refused, and nothing
is written to it.

7.2 **The runner records the archive.** Archiving MUST set a new optional `archived` field on
`RunRecord` with the channel and the time. The runner writes the field through the run-store port:
a `RunStorePort` method that both `FileRunStore` and `MemoryRunStore` implement. Atlas MUST NOT
write it. Atlas's archive action calls the runner command `leafcutter archive <run-id>` (working
name) with a fixed argument list. Archiving MUST NOT change the run's state, its `state_revision`,
its checkpoint or its ledger.

7.3 **Only a person archives or unarchives.** Archive and its reverse, `leafcutter unarchive
<run-id>` (working name), are person actions. Each needs a verified `atlas` or `terminal`
channel with a channel proof whose `interaction_id` slot holds `archive:<run_id>` or
`unarchive:<run_id>`. Anything else MUST be refused with `channel_unverified`. An agent session
MUST NOT hide a run from the person's view.

7.4 **Hidden by default, still readable.** The default run list MUST leave archived runs out for
every caller (agent session, Atlas, terminal), so all callers still see the same list (DK-900e-2).
An explicit option, `--include-archived` in the command and a toggle in Atlas, MUST list them with
the marker `archived`. Status, result and per-step usage by run id MUST stay readable for an
archived run. If the derived Neo4j index carries the flag, it MUST copy it from the run record
and stay derived (ADR-084 Amendment 2 A2.3).

7.5 **Nothing is deleted.** Archiving MUST NOT delete, move or truncate the run directory,
`checkpoints.sqlite`, the run-store files, the ledger or any artifact. It MUST NOT clear or ask to
clear a workspace. Workspaces follow only the workspace maker's rules. Unarchive restores the
default listing and changes nothing else.

7.6 **Archive is not retention.** Archiving is not the retention rule that ADR-084 Operational asks
for. Any pruning of run directories needs its own decision, and a person must choose it
(ACD-2100c-5).

### A1.8 Widenings of ADR-085

- **§1.2** gains pause, resume of a paused run (through continue/resume), archive and unarchive.
- **§1.1** lists runs without archived ones by default (7.4). The state list stays six, plus the
  markers `pausing`, `paused` and `archived`.
- **§3.1** person gates are a `HumanQuestion`, an approval, a cancel, a pause, the resume of a
  paused run, an archive and an unarchive.
- **§3.5**: the session cookie and the `Origin`/`Host` checks MUST guard the new pause, resume,
  archive and unarchive endpoints too.
- **§4.2**: Atlas's write surface MUST be only the run-control API: start, answer, cancel, continue
  (resume), pause, archive and unarchive. Every other route stays `GET`.
- **§5.1**: continue still needs no person channel, except for a run with an open pause (6.6).
- **§5.2**: a session MUST NOT pause a run, resume a paused run, archive a run or unarchive one.
- **§2.2 is unchanged**: Atlas writes no ledger entry, checkpoint or run file. Every pause, resume
  and archive is written by the runner.

## Consequences

### Positive

- The person can stop a long or costly run without losing it, and pick it up later from the same
  checkpoint. No finished node runs again, and no model call is cut off in the middle.
- A paused run is protected twice. No agent can continue it in the person's name, and no clean-up
  pass clears its workspace.
- The six-state vocabulary, the one restart verb and "Atlas writes no run file" all survive. Every
  caller still sees the same run list.
- The run list stays readable as runs pile up, and no run record or audit trail is lost.

### Negative

- "Waiting for a person" now has two causes, a pending question or a pause. Every consumer must
  read the `paused` marker: the status block, the agent wake-up (DK-900e-3), the where-to-answer
  rule (DK-1000c-1-i) and the ACD-1300d waiting list.
- A pause is not instant. A long agent node finishes first, and its model usage is spent. A person
  who needs an immediate stop must cancel.
- `RunRecord` gains three optional fields (`pause`, `archived` and the workspace branch), on top of
  the three that ADR-084 §9.7 adds. The run-store port gains methods for pause, archive and listing
  with archived runs.
- The workspace maker must now read graph runs' records, not only E2 pause records, to fill
  `paused_runs`.

### Operational

- **Five new stable reason codes or markers.** `not_running` and `not_finished` are new reason
  codes; `pausing`, `paused` and `archived` are new markers. They MUST be listed in the DK-900e-4
  reference. `channel_unverified` is reused, so no new interaction-core code is added.
- **The workspace contract must change.** The `check_answer.paused_runs` contract on
  `ac/workspace-lifecycle-redesign` must gain `pause_kind` before that branch merges. Until then a
  person pause fills `gate_id` with its resume node (6.7).
- **Archived runs still take disk space.** They count toward the retention rule that ADR-084
  Operational still owes.

## Alternatives

- **No pause.** Rejected. The person's only choices would be to cancel, losing the run for good
  (DK-900f-5 `cancelled_or_superseded`), or to let it keep spending model usage. The person asked
  for neither.
- **Cancel plus continue only.** Rejected. Cancel is final, and no later answer or resume
  continues a cancelled run. Killing the process so that continue picks the run up later is no
  substitute. Under ADR-085 §5.1 and DK-900f-2, any agent session could continue the run without a
  person. The node in flight would also lose its attempt and run again (ADR-084 §9.6).
- **Paused as a seventh state (`RunStatus.PAUSED`).** Rejected. It breaks DK-900e-2's six-state
  vocabulary, the 2026-12-21 decision that kept `blocked` from becoming a seventh state, and ADR-084
  §9.7's "a new `RunStatus` value MUST NOT be added". Every reader of the six states would change.
  A marker on `waiting_human` gives the same information.
- **Pause mid-node (stop the host CLI at once).** Rejected. The attempt would write no `result.json`
  and would run again on resume (ADR-084 §9.6). That wastes the model call and can leave half-written
  drafts. Cancel remains the immediate stop.
- **A separate `unpause` verb.** Rejected. ADR-084 §9.4 makes `leafcutter resume` the only restart
  verb. A second verb would need its own fingerprint check, `worktree ensure` and checkpoint load.
- **Real delete of a finished run.** Rejected. The run directory and checkpoint are the only
  canonical run state (ADR-084 §5.3, Amendment 2 A2.1). The ledger is the record of who answered and
  approved (ADR-060 §2, ADR-085 §3.2). ACD-2100c-5 lets work be thrown away only when the person
  chooses to. Hiding gives the requested clean list without losing any of that.
- **Archive stored by Atlas (its own file or browser storage).** Rejected. Atlas writes no run file
  (ADR-085 §2.2). The terminal and agent sessions would see a different list from Atlas, which
  breaks DK-900e-2.

## Follow-up (not edited by this amendment)

These ACs and sections change because of this amendment. No AC is edited here.

| Item | What changes |
|---|---|
| DK-900e-2 | `run_states.json` gains the `paused` and `pausing` markers on waiting for a person and running, and the `archived` marker. The default list hides archived runs, and `--include-archived` shows them. The status of a paused run names the pause and where to resume. |
| DK-900e-1 | The command-name constants in `kernel/graphs/cli.py` gain pause, archive and unarchive. |
| DK-900e-3 | A person pause wakes the waiting agent session once as waiting for a person, with the `paused` marker and where to resume, not a question. |
| DK-900e-4 | The reference lists pause, resume of a paused run, archive and unarchive. It lists the markers `pausing`, `paused` and `archived`, the codes `not_running` and `not_finished`, and who may do each action. |
| DK-900f (L1), DK-900f-1-iv pattern | Add "only you pause, resume or archive" leaves. An agent's pause, resume of a paused run or archive is refused and the run is untouched. |
| DK-900f-2 | Continue refuses a run with an open pause without a person channel. Status reports `can_continue false` and `resumable_by_person true`. |
| DK-900f-5 | Confirm that pause, resume and archive reuse `channel_unverified`, with no new interaction-core code. |
| DK-1000c-1-i | The one where-to-answer rule also names where to resume a paused run. |
| BO-4600b (L1), BO-4600b-2 | "Stop or restart" gains pause, resume and archive from the same screen, each confirmed with the run command's answer. |
| BO-4600b-3 | The four-request refusal covers the pause, resume, archive and unarchive endpoints. |
| ADR-085 §1.1, §1.2, §3.1, §3.5, §4.2, §5.1, §5.2 | Widened as A1.8 states. ADR-085 carries a short body pointer to §6 and §7. |
| ADR-084 §9.4, §9.7 (Amendment 1) | Add a pointer: resume of a paused run is a person gate (6.5), and `RunRecord` gains `pause`, `archived` and the workspace branch. |
| `workspace-lifecycle.flow.json` (`prove-safe`, `decide-clearing`) and `workspace-in-workflows.flow.json` (`plan-paused`), branch `ac/workspace-lifecycle-redesign` | `paused_runs` lists person-paused graph runs, read from the run store, and gains the optional `pause_kind`. |
| `plan-a-feature-langgraph.flow.json` (`pauseResume`) | Add a person-pause scenario next to the gate pause. |

## References

- [ADR-085](../../ADR-085-atlas-controls-runs.md) §1.1, §1.2, §1.4, §2.2, §3.1–§3.5, §4.2, §5.1,
  §5.2: the rules this amendment widens.
- [ADR-084](../../ADR-084-langgraph-is-the-orchestration-runtime.md) §5.3;
  [Amendment 1](../ADR-084/amendment-1-node-failure-and-restart.md) §9.4–§9.7;
  [Amendment 2](../ADR-084/amendment-2-derived-graph-index-and-checkpointer-port.md) A2.1–A2.3.
- [DK-900e-2](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900e-2.yaml),
  [DK-900e-4](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900e-4.yaml),
  [DK-900f-1](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900f-1.yaml),
  [DK-900f-2](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900f-2.yaml).
- [BO-4600b-2](../../../../acceptance-criteria/build-orchestration/BO-4600-answer-any-run/BO-4600b-2.yaml),
  [BO-4600b-3](../../../../acceptance-criteria/build-orchestration/BO-4600-answer-any-run/BO-4600b-3.yaml).
- [ACD-2100c-5](../../../../acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100c-5.yaml):
  work is thrown away only when the person chooses.
- `workspace-lifecycle.flow.json` and `workspace-in-workflows.flow.json` on branch
  `ac/workspace-lifecycle-redesign` (commit `2730546d9`, 2026-12-22): a paused run keeps its
  workspace.
