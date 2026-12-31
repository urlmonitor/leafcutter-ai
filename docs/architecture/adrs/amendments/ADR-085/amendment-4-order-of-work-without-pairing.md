---
title: "ADR-085 Amendment 4 — The board may change the order of work without a paired browser"
description: "Full text of Amendment 4 (2026-12-30, Accepted) to ADR-085. It is part of ADR-085, not a separate ADR. It adds §10: a person may change the order of the project's work and the person's own 'this before that' links in Atlas from any browser on the same machine, without the session cookie. The Origin and Host checks stay. Starting, answering, cancelling and continuing runs keep the pairing."
type: "adr"
status: "active"
created: "2026-12-30"
last_updated: "2026-12-30"
deciders:
  - BrainCandy
components:
  - atlas_frontend
  - build_orchestration
related_docs:
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-2-input-and-send-back.md
  - docs/acceptance-criteria/build-orchestration/BO-4900-decide-what-automated-work-goes-first-and-have-everyone-see/BO-4900a-6.yaml
  - docs/acceptance-criteria/build-orchestration/BO-4900-decide-what-automated-work-goes-first-and-have-everyone-see/BO-4900b-3.yaml
related_code:
  - leafcutter-web/lib/run-control/run-command.ts
  - leafcutter-web/app/runs/page.tsx
---

# ADR-085 Amendment 4 — 2026-12-30 — The board may change the order of work without pairing

> This is the full text of an amendment to
> [ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs](../../ADR-085-atlas-controls-runs.md).
> It is part of ADR-085, not a separate ADR, and has no ADR number of its own. It adds §10 to
> ADR-085 and widens the rules A4.1 names. Rules 10.1–10.5 below are cited as ADR-085 §10.x.

| Field | Value |
|---|---|
| Amends | Adds §10 (rules 10.1–10.5). Widens §1.2, §3.5 and §4.2 (see A4.1). |
| Status | Accepted (BrainCandy, 2026-12-30). |
| Date | 2026-12-30 |
| Deciders | BrainCandy |
| Driven by | [BO-4900a-6](../../../../acceptance-criteria/build-orchestration/BO-4900-decide-what-automated-work-goes-first-and-have-everyone-see/BO-4900a-6.yaml) and [BO-4900b-3](../../../../acceptance-criteria/build-orchestration/BO-4900-decide-what-automated-work-goes-first-and-have-everyone-see/BO-4900b-3.yaml) |
| Supersedes this ADR? | No. ADR-085's decisions stand, with the widenings in A4.1. |

All of it is **planned**. No code exists yet.

## Context

- BrainCandy wants to move work up and down on the run board, and to say there that one piece of
  work comes before another.
- §4.2, as Amendments 1 and 2 widened it, lists everything Atlas may write. The order is not in the
  list.
- §3.5 demands a paired browser for every write. Pairing (BO-4600b-3) is not built.
- The pairing protects decisions about a run: an answer, an approval, a cancel. The order decides
  nothing of that kind. It approves nothing and starts nothing, and it can be changed back.

## Decision

### 10. The order of work

10.1 **Atlas may change the order.** Atlas MUST let a person move an entry of the project's order, and
set or take back a "this before that" link of their own. It does so only through the run command
(`leafcutter order move`, `leafcutter order link`, `leafcutter order unlink`), with fixed argument
lists and without a shell. The rules of the order stay in that command.

10.2 **No pairing.** These changes MUST NOT require the session cookie of §3.5. They work from any
browser on the machine Atlas runs on.

10.3 **Origin and Host are still checked.** A change MUST be refused, before any process starts, unless
its `Host` is `localhost` or `127.0.0.1` with Atlas's port and its `Origin` names the same host and
port. A request without an `Origin` MUST be refused.

10.4 **Nothing else goes without pairing.** Starting, answering, cancelling and continuing a run keep the
cookie, and so does everything Amendments 1 and 2 added. A change of the order MUST NOT start, answer,
stop or continue a run, and MUST NOT change the priority or any other field of a requirement.

10.5 **An agent session only proposes.** The run command MUST refuse a move or a link from inside an agent
session (§3.4 names the markers). A session may propose a place, which moves nothing.

### A4.1 Rules of ADR-085 this amendment widens

- **§1.2** gains change the order of work and set or take back a "this before that" link.
- **§3.5**: the cookie is not required for these changes. The `Origin` and `Host` checks MUST guard them.
- **§4.2**: Atlas's write surface MUST be only the run-control API: start, answer, cancel, continue
  (resume), pause, archive, unarchive, give input, send work back and **change the order of work and the
  person's links**. Every other route stays `GET`.

**Unchanged:** §3.1–§3.4 and §3.6 on the person channel, and §4.3. The order lies in the run root, not in
the repository.

## Consequences

### Positive

- The order can be changed on the board before the pairing is built.
- A move needs no pull request and no terminal.

### Negative

- Any program on the same machine can send a request with a fitting `Origin` and `Host`, and so change
  the order. An agent that sets out to do so can (§3.7). The harm is a wrong order, which the board
  shows and the person can change back.
- Atlas has two kinds of writes, one with the cookie and one without. A new write MUST take the cookie
  unless a later amendment says otherwise.

### Operational

- If Atlas was started from an agent session, the run command sees that session's marker and refuses
  the change. The board shows this reason.

## Alternatives

- **Wait for the pairing.** Rejected. It protects decisions, and the order is none; the board would stay
  without the controls until BO-4600b-3 is built.
- **Change the order only in the terminal.** Rejected. BrainCandy wants to see what has to come first and
  move it in the same place.
- **Drop the `Origin` and `Host` checks as well.** Rejected. Then any website open in the browser could
  change the order.

## References

- [ADR-085](../../ADR-085-atlas-controls-runs.md) §1.2, §3.1–§3.7, §4.1–§4.3;
  [Amendment 1](amendment-1-pause-and-archive-runs.md) A1.8;
  [Amendment 2](amendment-2-input-and-send-back.md) A2.1.
- [BO-4600b-3](../../../../acceptance-criteria/build-orchestration/BO-4600-answer-any-run/BO-4600b-3.yaml),
  the pairing.
