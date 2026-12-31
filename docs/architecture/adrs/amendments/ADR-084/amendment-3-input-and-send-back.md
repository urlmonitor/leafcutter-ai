---
title: "ADR-084 Amendment 3 — Input to a running run, and sending finished work back"
description: "Full text of Amendment 3 (2026-12-25, Accepted) to ADR-084. It is part of ADR-084, not a separate ADR. It adds §10: a run takes recorded input for its next working agent step, and finished work can be sent back to an earlier agent step, which moves the run forward on the same thread to a new pass of that step and of everything after it. Agents, chat sessions included, get three rounds per matter before the person is asked. Resume still cannot choose a step, and nobody edits graph state."
type: "adr"
status: "active"
created: "2026-12-25"
last_updated: "2026-12-25"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - decision_kernel
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/amendments/ADR-084/amendment-1-node-failure-and-restart.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-1-pause-and-archive-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-2-input-and-send-back.md
  - docs/product-truth/flows/leafcutter/give-feedback-in-a-run.flow.json
  - docs/acceptance-criteria/decision-kernel/DK-1200-steer-running-work/DK-1200.yaml
related_code:
  - kernel/graphs/runtime.py
  - kernel/graphs/model_step.py
  - kernel/interaction/core.py
  - kernel/persistence/run_store.py
---

# ADR-084 Amendment 3 — 2026-12-25 — Input to a running run, and sending finished work back

> This is the full text of an amendment to
> [ADR-084: LangGraph Is Leafcutter's Orchestration Runtime](../../ADR-084-langgraph-is-the-orchestration-runtime.md).
> It is part of ADR-084, not a separate ADR, and has no ADR number of its own. It adds §10 to
> ADR-084. Rules 10.1–10.9 below are cited as ADR-084 §10.x.

| Field | Value |
|---|---|
| Amends | Adds §10 (rules 10.1–10.9). Changes one sentence in §9.6 and adds one each to §9.3 and §9.4 (see A3.1). |
| Status | Accepted (BrainCandy, 2026-12-25), including the count of rounds (10.7) and the refusal while earlier work is still being redone (10.3). |
| Date | 2026-12-25 |
| Deciders | BrainCandy |
| Driven by | [DK-1200](../../../../acceptance-criteria/decision-kernel/DK-1200-steer-running-work/DK-1200.yaml) "Steer work while it runs, not only when it asks you" |
| Supersedes this ADR? | No. ADR-084's decisions all stand, with the changes in A3.1. |

Everything here is **planned**. It covers the graph routes only, not the JavaScript fast lane.

## Context

BrainCandy wants a person or an agent to add input to a run at any time, to hand a finished agent
step its work back with feedback, and agents to ask each other. A send-back chooses the step a run
goes on from and changes its state. §9.4 forbids both, because it was written for restarting after a
failure.

**What the code does today** (read, not run, on `origin/main` at `daecf44bd`; paths are below
`kernel/graphs/` unless they say otherwise):

| Fact | Where | Consequence |
|---|---|---|
| The planning route already moves a checkpoint to an earlier node of the same stage, by writing state as a named node | `planning/drive.py:117-127` | The checkpointer can do a send-back on the same thread. |
| LangGraph 1.2.12 can stop before every node | `langgraph/pregel/_algo.py:155-185` | A boundary check between steps is possible. |
| One process holds `drive.lock` for the whole drive, agent calls included | `plan_feature.py:64-74,101` | Recording input must not wait for that lock. |
| `run.json` is written only if `state_revision` is unchanged, but route graphs never raise that number | `runtime.py:94-101`, `kernel/persistence/run_store.py:135-145` | Two writers can overwrite each other. Input must not live in `run.json`. |
| A completed step is reused by step name and wanted attempt, and most steps always want attempt 1 | `runtime.py:151-164,190-193`; `save_steps.py:161` | A step that is sent back would be skipped, its save included. |
| A gate's question id is built from run and gate only | `planning/gate_steps.py:57-60` | Asked again, a question would meet its old answer in the ledger. |
| The planning graph has no edge to an earlier stage | `planning/graph.py:53-69` | Each route must gain them. |
| `leafcutter resume`, pause and a recorded route fingerprint do not exist | `run_control.py` command table | They must be built first or together with this. |
| The build route has no graph module | `kernel/graphs/` | It can be built with §10 from the start. |

So the checkpoint design allows §10. The step reuse, the question ids and the route edges do not yet.

## Decision

### 10. Input and send-back *(planned)*

10.1 **Two actions, neither of them a restart.** *Input* is text for a later agent step. A
*send-back* hands one finished agent step its work back with feedback. A send-back MUST name its
target step and carry feedback. It MAY name a spot and ask for new tests. `leafcutter resume` keeps
its meaning and still takes no step.

10.2 **Record first.** Each input and send-back MUST be written word for word, before anything acts
on it, as its own create-once file in the run directory, with its giver, verified channel (ADR-085
§3.2) and time. An agent step inside the run gives either one only in its typed `CapabilityResult`,
with a payload schema from the shared catalog, and the runner writes the file. A person or a chat
session uses the run command (ADR-085 §8). Recording MUST take the short per-run lock that answers
and cancels take, and MUST NOT wait for the lock of the driving process. The runner MUST take the
same short lock when it writes a run's end, so nothing is accepted by a run that has just ended.

10.3 **Effect only between steps.** A running step MUST finish undisturbed. The runner, holding the
drive lock, MUST read the recorded send-backs before each next step starts.

- A run waiting for a person: the runner applies the send-back at once and the open question closes
  as superseded (10.6).
- A paused run stays paused, and a failed restartable run stays failed. The send-back applies when
  the run is resumed.
- If the run ends first, input is marked not used and a send-back is marked lapsed. The run's report
  names both.
- If several send-backs wait at one boundary, the run goes to the earliest target, and each target
  starts with its own feedback.

A send-back MUST be refused with a named reason, changing nothing, when it has no feedback, when the
target has not run, when the run has ended, when the same target already has a send-back waiting,
when an applied send-back has marked the target to be redone and it has not finished again, or while
the step that last got work back has started again and has not finished. A send-back to a different
step is accepted while an earlier one is only recorded; the run then goes back to the earliest
target.

10.4 **Forward, never back in time.** The runner MUST apply a send-back as a new checkpoint on the
same thread, through one declared graph node whose edges lead to the route's agent steps. It MUST
NOT load, fork or delete an earlier checkpoint. Only the route's position and the later steps'
standing change. Recorded inputs, answers, rounds, attempts, usage, commits and the pull request
stay. Commits and pushes MUST NOT be undone: redone work is added on the same branch and pull
request. The checkpoint MUST hold the ids of the send-backs it has applied, so that a crash applies
none twice and loses none.

10.5 **Everything after the target counts again only when it has run again.** Before the target
starts, the runner MUST withdraw the done mark and mark the target and every later step already
reached as to be redone. Each MUST run again in route order as a new *pass*: agent and code steps
are repeated, gates are asked again. None is left out silently. Attempt numbers go on counting from
disk. An attempt from an earlier pass MUST NOT be adopted, and stays readable. The retry limit
(§9.9) counts within one pass.

10.6 **Feedback is never an approval.** Input, a send-back and an agent's answer MUST NOT answer,
close with a decision, or resume a gate (§4.1). Closing a question as superseded records no answer.
An approval given after the target step MUST stop counting when the send-back applies. Its ledger
entry stays. The gate MUST ask again under a new interaction id, and an answer to the old id MUST be
refused with `cancelled_or_superseded`.

10.7 **Three rounds between agents.** Agents MAY send the same matter back three times, and MAY ask
three times on the same matter. Send-backs and questions are counted separately. A send-back from a
chat session (ADR-085 §8.4) counts as an agent's, in the same count as those of the agent steps. The
runner MUST hold back the fourth and open a person gate. If another question is already open, it
stays open and is answered first. For a send-back it offers: send back once more, accept as it is,
cancel. For a question the person answers it, and any further agent question on that matter MUST go
to the person. "Once more" allows exactly one further round, then the person is asked again. A
person has no limit, but a person's own send-back gives the agents no new rounds: a count that is
used up stays used up.

What counts as the same matter: an agent's send-back or question that names an earlier one continues
that matter, and the same named spot or test is always the same matter. One that names neither an
earlier item nor a spot or test MUST count toward the latest matter with the same target step (for a
question, the step of the asked role). Only a different named spot or test starts a new matter, or
the first send-back or question to that step. The runner keeps the count, never the agent or the
session.

10.8 **Agents ask through the graph.** An agent's question to another role is a WAITING result under
§9.3. The runner MUST start the asked role as its own step (§2.1) without the right to change files,
then continue the asking agent in the same attempt. An answer that means finished work must change
becomes a send-back.

10.9 **Input reaches the next step with work of its own.** That is the next agent step to start, or
the later one the input names, never a step started only to answer a question. The step MUST get all
input waiting for it in the order given, marked with whether a person or an agent gave it, as part of
its recorded context and within its token allowance. If it does not fit, the run MUST stop
restartably before the model is called, with the input kept whole. A rerun after a crash gets the
same input again.

### A3.1 Sentences of Amendment 1 that change

| Rule | Original sentence | New text |
|---|---|---|
| §9.4 | "Before resuming, the person MAY change provider, model tier, limits or environment, and MUST NOT change graph state." | The sentence stays. Added after it: "A send-back (§10) is not a resume: it is recorded, and the runner, not the person, moves the run." |
| §9.6 | "On resume, an attempt whose `result.json` holds a COMPLETED result MUST be adopted without running the agent again." | "On resume, an attempt **of the step's current pass (§10.5)** whose `result.json` holds a COMPLETED result MUST be adopted without running the agent again." |
| §9.3 | "This continuation is not a retry and does not count toward the retry limit (9.9)." | The sentence stays. Added after it: "A question to another role counts toward the three question rounds of §10.7." |

**Unchanged and still forbidden:** `--from <step>` or any other choice of step on resume (§9.4);
editing graph state by hand (§9.4); continuing under a different route fingerprint (§9.5); an agent
calling an agent inside its own step (§2.1); resuming a gate with a value that did not pass the
submission check (§4.1).

## Consequences

### Positive

- One mechanism serves the terminal, Atlas and agents. A crash loses no feedback.
- The history stays complete: every pass, round and earlier approval can still be read.

### Negative

- A send-back is expensive. Sending back to the test writer from the merge question repeats almost
  the whole build, including steps whose outcome will not change.
- The run cannot return the workspace to how it was. The redone step starts from today's files.
- The new edges change each route's fingerprint. A run recorded under the old one refuses to resume
  (§9.5). Today no run records a fingerprint, so building §10 first strands none.

### Operational

- **The present code cannot do §10 yet.** As it stands:
  - a sent-back step would be skipped, because a completed attempt 1 is reused whatever the pass;
  - a gate asked again would find its earlier answer, because its question id does not change;
  - an answer to a superseded question is not recognised as such: `core.py` knows the refusal, but
    `answering/operations.py:209` hands it no superseded ids;
  - the planning graph has no edges back to earlier stages, and the build route has no graph;
  - nothing records or counts inputs, send-backs or rounds;
  - `leafcutter resume`, pause and the recorded route fingerprint are missing.
- New reason codes and the lapsed state MUST be listed in the DK-900e-4 reference.

## Alternatives

- **Load the checkpoint from before the target step and fork from it.** Rejected. It is the shortest
  way in LangGraph, but the old state knows nothing of later commits, the pull request, inputs or
  used rounds, while the files in the workspace stay new. State and files would disagree.
- **`leafcutter resume --from <step>`.** Rejected. It would let a restart skip or repeat work without
  a reason on record, which is what §9.4 prevents. It also could not serve a run that has not stopped.
- **Redo only the target step.** Rejected. Tests, review and approvals would vouch for work they
  never saw.
- **One shared count for questions and send-backs.** Rejected by BrainCandy. Asking first would use up
  the rounds for the correction that the answer calls for.
- **Stop the running step at once.** Rejected by BrainCandy. It wastes the model call and can leave
  half-written files (ADR-085 §6.1).

## Follow-up (not edited by this amendment)

| Item | What changes |
|---|---|
| DK-900f-5, DK-900a-2 | A question asked again has a new id. |
| BO-4600e-2, BO-4600e-2-i | Adoption looks only at the current pass. |
| `run-feedback.mock.json`, `WorkHandback.round` | "counted per pair of steps in one run" becomes "counted per matter". |
| `give-feedback-in-a-run.flow.json`, `send-back-refused` | Add the fourth refusal reason: steps are still being redone. |
| Flow and `WorkHandback.channel` | Add `session` as a sender of a send-back, counted as an agent. |

## References

- [ADR-084](../../ADR-084-langgraph-is-the-orchestration-runtime.md) §1.4, §2.1, §4.1, §5.1–§5.3;
  [Amendment 1](amendment-1-node-failure-and-restart.md) §9.3–§9.6, §9.9.
- [ADR-083](../../ADR-083-standalone-agent-execution-and-context.md) §1, §3.
- [ADR-085](../../ADR-085-atlas-controls-runs.md) §3.1, §3.2;
  [Amendment 1](../ADR-085/amendment-1-pause-and-archive-runs.md) §6.1;
  [Amendment 2](../ADR-085/amendment-2-input-and-send-back.md): who may give input and send back.
