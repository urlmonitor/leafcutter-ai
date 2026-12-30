---
title: "ADR-085 Amendment 3 — A chat session may pass a person's answer on, recorded as passed on"
description: "Full text of Amendment 3 (2026-12-30, Accepted) to ADR-085. It is part of ADR-085, not a separate ADR. It adds §9: a Claude Code or Codex session may pass the person's answer on to a waiting graph run with the person's own words and when they were said. The answer is recorded under a third channel, relayed, never as a terminal or Atlas answer. It is a record, not a proof. Cancelling and decision runs stay out."
type: "adr"
status: "active"
created: "2026-12-30"
last_updated: "2026-12-30"
deciders:
  - BrainCandy
components:
  - decision_kernel
  - build_orchestration
related_docs:
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-2-input-and-send-back.md
  - docs/how-to/answer-or-cancel-a-waiting-run.md
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900f-1-v.yaml
related_code:
  - kernel/graphs/answering/relaying.py
  - kernel/persistence/relay.py
  - kernel/interaction/core.py
---

# ADR-085 Amendment 3 — 2026-12-30 — A chat session may pass a person's answer on

> This is the full text of an amendment to
> [ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs](../../ADR-085-atlas-controls-runs.md).
> It is part of ADR-085, not a separate ADR, and has no ADR number of its own. It adds §9 to
> ADR-085 and widens the rules A3.1 names. Rules 9.1–9.8 below are cited as ADR-085 §9.x.

| Field | Value |
|---|---|
| Amends | Adds §9 (rules 9.1–9.8). Widens §2.3, §3.1, §3.2, §5.2 and §5.3 (see A3.1). |
| Status | Accepted 2026-12-30, with the approval of DK-900f-1-v. |
| Date | 2026-12-30 |
| Deciders | BrainCandy |
| Driven by | [DK-900f-1-v](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900f-1-v.yaml) |
| Supersedes this ADR? | No. ADR-085's decisions stand, with the widenings in A3.1. |

It covers the graph routes only.

## Context

- §3 gives a person two ways to answer: Atlas and an interactive terminal. Away from the desk
  BrainCandy has neither, but talks to an agent session from the phone.
- §2.3 and §5.2 forbid that session to carry the answer. The run then waits until BrainCandy is
  back, although the decision has been made.
- Without a permitted way, a helpful session looks for another one: the answer key lies under the
  same user account (§3.7). An answer made that way would read as the person's own.

## Decision

### 9. A passed-on answer

9.1 **A session may pass an answer on.** A Claude Code or Codex session MAY call
`leafcutter relay <run-id> <interaction-id> <state-revision>` with the answer, the person's words and
the time they were said on stdin. It needs no terminal, prompt or proof. The session decides nothing:
without words of the person that carry the decision it MUST NOT call the command. A call without the
words, without their time or with a time in the future MUST be refused, and so MUST one from outside an
agent session.

9.2 **A channel of its own.** The ledger entry MUST record the channel `relayed` and a relay block: the
kind of session, the words character for character and when they were said. The channel and the block
MUST NOT exist without each other. `relayed` is not a person channel: no proof can make it, and
`submit` and `cancel` MUST refuse it.

9.3 **The recorded actor is the person.** The decision is theirs, and a question takes only a human
actor (`human_answer.v1`). The entry's `answerer`, which names a person whose own channel was
verified, MUST stay empty. The run's last status change MUST name the session, not the person.

9.4 **Same checks, same effect.** A passed-on answer MUST take the same check, ledger and continuation
as every other answer. It counts as the person's at every gate of a graph route that takes it, the
merge question included. The first recorded answer wins, whichever way it came.

9.5 **One question per call.** A call names one question and holds one answer. One sentence of the
person MUST NOT settle several questions in one call.

9.6 **Cancelling stays the person's.** Cancelling a run MUST NOT be passed on. Nor MUST a gate's own
`cancel`, which removes files. Decision runs take no passed-on answer yet.

9.7 **Visible for good.** The run list, the status and the result MUST show every passed-on answer with
its channel, the words, their time and the kind of session, also after the run has gone on.

9.8 **A merge needs new words.** The choice that merges MUST be refused when the words were said before
that merge question was asked. A merge asked again is a new question and needs new words. Every other
answer, also the other choices of the merge question, MAY rest on earlier words.

### A3.1 Widenings of ADR-085

- **§2.3**: a session MAY carry an answer under §9. It still MUST NOT carry the question in place of
  the run store: the words it passes on are the person's, the question stays the stored one.
- **§3.1**: a `HumanQuestion` or an approval of a graph run is also satisfied by an answer passed on
  under §9. A cancel is not. There are still exactly two person channels.
- **§3.2**: the recorded channels gain `relayed`. An approver behind it is recorded as the deciding
  person with the session that passed it on, never as a verified answerer.
- **§5.2**: a session still MUST NOT answer in its own right or cancel. It MAY pass an answer on.
- **§5.3**: the kernel skill serves decision runs, so it stays without an answer path.

**Unchanged:** `leafcutter answer` refuses an agent session, and `submit` needs a proof (§3.4). Input
and send-back of a session count as an agent's (§8).

## Consequences

### Positive

- A decision made on the phone reaches the run at once.
- Whoever reads the run later sees that the answer was passed on, by what and on which words.

### Negative

- **It is a record, not a proof.** Nothing checks that the person said the words. A dishonest agent
  could invent them, and could pass its own choice off as the person's. The same holds for a session
  that misreads what the person meant.
- That includes the merge question, and a merge cannot be undone. §9.8 keeps old words from approving
  one, but the time is the session's word too.
- The session's kind comes from its environment (`CLAUDECODE`, `CODEX_THREAD_ID`), which any program can
  set.

### Operational

- An install older than this one that shares the run folder cannot read a run with a passed-on answer
  and lists it as unreadable. Update every install that shares the folder.
- Words said before the question was asked are accepted, except for a merge (§9.8). The run shows both
  times.
- Some shells replace characters on the way, for example Windows PowerShell 5.1. A session sends them
  as JSON escapes. Input that is not UTF-8 or holds U+FFFD is refused; other damage cannot be told
  from what the person said.

## Alternatives

- **Let the session answer through the terminal channel.** Rejected. The record would claim that the
  person typed it.
- **Record the session as the actor.** Rejected. The session decides nothing, a question takes only a
  human actor, and the same answer given again at the terminal would count as a different one.
- **Use the submission's `relayed_by` field.** Rejected. The submitter writes it, so it is no evidence
  (§3.1), and it is part of the content hash, with the same effect.
- **Ask the person to confirm in Atlas.** Rejected for now. Atlas takes no answers yet and binds
  localhost, so the phone does not reach it.

## Follow-up (not edited by this amendment)

| Item | What changes |
|---|---|
| Atlas run page | Shows the last status change with its channel today. A lasting block for `relayed_answers` needs new layout. |
| §3.6 deny rules | When the node launcher gets them, they also cover `leafcutter relay`. |
| DK-900f, last sentence | "an agent … can never answer or cancel one in your name" needs the exception of §9. |

## References

- [ADR-085](../../ADR-085-atlas-controls-runs.md) §2.3, §3.1–§3.7, §5.2, §5.3;
  [Amendment 2](amendment-2-input-and-send-back.md) §8.
- [How to answer or cancel a waiting run](../../../../how-to/answer-or-cancel-a-waiting-run.md)
