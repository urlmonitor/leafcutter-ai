---
title: "ADR-085 Amendment 2 — Giving a run input and sending work back from Atlas, the terminal or a chat session"
description: "Full text of Amendment 2 (2026-12-25, Accepted) to ADR-085. It is part of ADR-085, not a separate ADR. It adds §8: Atlas's run-control API gains two actions, give input and send work back, both carried out by the runner's command. A person's come with a channel proof; a Claude Code or Codex session may do both too, but always counts as an agent, within the agents' three rounds. Neither action ever answers a person gate, and Atlas still writes no run file."
type: "adr"
status: "active"
created: "2026-12-25"
last_updated: "2026-12-25"
deciders:
  - BrainCandy
components:
  - atlas_frontend
  - decision_kernel
  - build_orchestration
related_docs:
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-1-pause-and-archive-runs.md
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/amendments/ADR-084/amendment-3-input-and-send-back.md
  - docs/product-truth/flows/leafcutter/give-feedback-in-a-run.flow.json
  - docs/product-truth/flows/leafcutter/work-dashboard.flow.json
  - docs/acceptance-criteria/decision-kernel/DK-1100-steer-running-work/DK-1100.yaml
  - docs/acceptance-criteria/build-orchestration/BO-4700-stay-in-charge/BO-4700f.yaml
related_code:
  - kernel/graphs/run_control.py
---

# ADR-085 Amendment 2 — 2026-12-25 — Giving a run input and sending work back from Atlas, the terminal or a chat session

> This is the full text of an amendment to
> [ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs](../../ADR-085-atlas-controls-runs.md).
> It is part of ADR-085, not a separate ADR, and has no ADR number of its own. It adds §8 to
> ADR-085 and widens the rules A2.1 names. Rules 8.1–8.6 below are cited as ADR-085 §8.x.

| Field | Value |
|---|---|
| Amends | Adds §8 (rules 8.1–8.6). Widens §1.2, §3.5, §3.6, §4.2 and §5.1 (see A2.1). Builds on [ADR-084 Amendment 3](../ADR-084/amendment-3-input-and-send-back.md) §10, which decides what the two actions do. |
| Status | Accepted (BrainCandy, 2026-12-25), including that a chat session may send work back and always counts as an agent (8.4). |
| Date | 2026-12-25 |
| Deciders | BrainCandy |
| Driven by | [BO-4700f](../../../../acceptance-criteria/build-orchestration/BO-4700-stay-in-charge/BO-4700f.yaml) and [DK-1100](../../../../acceptance-criteria/decision-kernel/DK-1100-steer-running-work/DK-1100.yaml) |
| Supersedes this ADR? | No. ADR-085's decisions all stand, with the widenings in A2.1. |

Everything here is **planned**. It covers the graph routes only.

## Context

- §4.2, as Amendment 1 widened it, lists everything Atlas may write. Giving input and sending work
  back are not in the list.
- §5.1 lets a session start a run and read its status, and Amendment 1 keeps "continue". BrainCandy
  steers much of the work from a chat session and wants input and send-back to work from everywhere.
- A run cannot check whether the person or the model is speaking in a chat session.
- Neither action answers a question, so §3.1's person gates do not cover them. It still matters who
  acted: a person has no round limit (ADR-084 §10.7), and an agent must not pass its words off as the
  person's.

**What exists** (read on `origin/main` at `daecf44bd`): the channel proof covers any id and content
(`channel_proof.py:110-117`), and one operation checks it for answers and cancels
(`answering/operations.py:142-152`). The run command has `list`, `status`, `run`, `answer`, `submit`
and `cancel`. Atlas has no write API yet.

## Decision

### 8. Input and send-back from outside the run *(planned)*

8.1 **The runner's command does both.** The one launcher MUST gain a command to give input and one to
send work back (working names `leafcutter tell` and `leafcutter send-back`). Atlas MUST call them
with a fixed argument list, passing the text as data on stdin (§1.4). Both work while Atlas is not
running. Atlas MUST NOT write the record itself (§2.2) or decide whether an action is possible: it
shows what the run's status offers, and the command's refusal word for word.

8.2 **A person's action carries a proof.** To count as a person's, an input or send-back MUST arrive
through `atlas` or `terminal` with the channel proof of §3.4. The proof's `interaction_id` slot holds
`input:<id>` or `send-back:<id>`, where the caller makes the id, its revision slot holds 0, and its
content hash covers the text, the target step, the spot, the wish for new tests and the earlier item
it continues. Sending the same id and content again MUST change nothing more. A request that claims a
person channel without a valid proof MUST be refused with `channel_unverified`, never kept as an
agent's.

8.3 **A session may give input, as an agent.** A Claude Code or Codex session MAY give a run input
without a proof. It MUST be recorded with channel `session` and shown everywhere, also to the agent
that receives it, as coming from an agent, whatever the session says about its source.

8.4 **A session may send work back, as an agent.** A Claude Code or Codex session MAY send a finished
step's work back without a proof. It MUST be recorded with channel `session` and count as an agent's
in every respect, whatever the session says about its source:

- It MUST use up one of the three rounds of its matter, in the same count as the agent steps'
  send-backs (ADR-084 §10.7). The runner MUST hold back the fourth and ask the person.
- Approvals that rest on the redone work stop counting, and the person is asked again (ADR-084 §10.6).

A session still MUST NOT answer the question that opens after the third round, or choose "once more"
there. That is a person gate (§3.1).

8.5 **Neither is ever an answer.** An input or send-back MUST NOT be written to the submission ledger
as an answer, whoever gave it, even if its text reads like an approval. An open question stays open on
input. A send-back may close it only as superseded, and the person is asked again (ADR-084 §10.6).
Neither action resumes a paused run, cancels a run or archives one.

8.6 **Show the cost first.** Before a person sends work back, Atlas and the terminal MUST show which
steps will run again and which approvals will be asked again, as the run command reports them. The
command's answer to a session MUST name the same steps and approvals.

### A2.1 Widenings of ADR-085

- **§1.2** gains give input and send work back.
- **§3.5**: the session cookie and the `Origin`/`Host` checks MUST guard the two new endpoints too.
- **§3.6**: the node launcher's deny rules also cover the two new commands. A step inside a run uses
  its typed result instead.
- **§4.2**: Atlas's write surface MUST be only the run-control API: start, answer, cancel, continue
  (resume), pause, archive, unarchive, **give input and send work back**. Every other route stays
  `GET`.
- **§5.1**: a session MUST also be permitted to give a run input (8.3) and to send work back (8.4), both
  recorded as an agent's.
- **§5.2** stands. A send-back that closes an open question as superseded does not answer it.

**Unchanged and still forbidden:** Atlas writing a ledger entry, checkpoint or run file (§2.2) or any
repository file, AC record or product-truth file (§4.3); a session answering a person gate or
cancelling (§5.2), or pausing, resuming a paused run or archiving (Amendment 1, A1.8); a session
relaying a question or an answer (§2.3); counting anything but an answer through a person channel as
an approval (§3.1).

## Consequences

### Positive

- The person can speak up on the screen where they follow the run, with the same result as in the
  terminal.
- It works from a chat session too, so the person need not change screens to hand work back.
- Each input and send-back shows who gave it, so an agent's words do not pass as the person's wish.

### Negative

- Atlas gains two write endpoints that take free text, which reaches agents. More attack surface, and
  §3.7's remaining risk applies: an agent of the same OS user could still forge a person's proof.
- What the person says in a chat session counts as an agent's. After three rounds they must decide in
  Atlas or a terminal, even if every round was their own wish.
- A session can withdraw approvals and set off paid work without the person confirming it. The three
  rounds bound this per matter, not across matters: by ADR-084 §10.7 a different named spot or test
  starts a new matter, from a session as from an agent step. The record shows every one as the
  session's.
- A session can fill a step's token allowance with input. The run then stops restartably (ADR-084
  §10.9).

### Operational

- **The present code cannot do §8 yet.** The run command has no command for input or send-back, the
  proof check is wired only to answers and cancels, no counter of rounds exists, and Atlas has no write
  API. What ADR-084 Amendment 3 lists as missing must be built first.
- The reference of DK-900e-4 MUST list both commands, their refusals and who may use them.

## Alternatives

- **Let a session only leave input, never send work back.** This was the first draft of 8.4. Rejected by
  BrainCandy on 2026-12-25: sending back has to work from everywhere, and much of the work is steered
  from a chat session. The draft's concern was that a session stands outside the three rounds. 8.4
  removes it: the runner counts by matter, not by sender, so a session cannot add rounds to a matter
  the agent steps have used up, and only the person can allow another round. Naming nothing does not
  help either: such a send-back counts toward the latest matter with the same target step (ADR-084
  §10.7).
- **Count a session's send-back as the person's, without a limit.** Rejected. The run cannot check who
  speaks in a chat session, so any agent session could then send work back without end.
- **Treat input as a person gate and refuse it from sessions.** Rejected. Input decides nothing.
- **Atlas writes the input file itself.** Rejected. Atlas would become a second writer of run state
  (§2.2), and its checks could differ from the terminal's.
- **Reuse `submit_interaction` for input.** Rejected. That entry point takes answers to an open
  question. Input without a question would weaken the check that keeps feedback from becoming an
  approval.

## Follow-up (not edited by this amendment)

| Item | What changes |
|---|---|
| BO-4600b-3 | The refusal of foreign requests covers the two new endpoints. |
| DK-900f-3 | The guide adds that a session may give input and send work back, and that both count as an agent's. |
| `run-feedback.mock.json`, `WorkHandback.channel` | Gains `session`. |

## References

- [ADR-085](../../ADR-085-atlas-controls-runs.md) §1.2, §1.4, §2.2, §2.3, §3.1–§3.7, §4.2, §4.3,
  §5.1, §5.2; [Amendment 1](amendment-1-pause-and-archive-runs.md) A1.8.
- [ADR-084 Amendment 3](../ADR-084/amendment-3-input-and-send-back.md) §10.
