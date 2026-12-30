---
title: "ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs"
description: "Atlas gains a localhost-only run-control surface that reads each LangGraph run's pending interrupt() payloads straight from the run store and takes a person's answers, so no LLM session spends tokens relaying questions and approvals. An answer counts as a person's only when it arrives through a person channel (Atlas or an interactive terminal command) that the graph verifies and records, not because the submission declares itself human. Amendment 2 (2026-12-25) adds §8: giving a run input and sending work back. Amendment 3 (2026-12-30) adds §9: a session may pass a person's answer on, recorded as passed on. Amendment 4 (2026-12-30) adds §10: the board may change the order of work without a paired browser."
type: "adr"
status: "active"
created: "2026-12-21"
last_updated: "2026-12-30"
deciders:
  - BrainCandy
components:
  - atlas_frontend
  - decision_kernel
  - build_orchestration
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-1-pause-and-archive-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-2-input-and-send-back.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-3-passed-on-answers.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-4-order-of-work-without-pairing.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/architecture/adrs/ADR-078-plan-feature-pause-resume-runtime.md
  - docs/architecture/adrs/ADR-060-source-of-truth-and-approval-authority.md
  - docs/architecture/adrs/ADR-024-interactive-pause-resume.md
  - docs/architecture/adrs/ADR-069-durable-log-root-for-workspaces.md
  - docs/architecture/components/atlas-frontend.md
  - docs/known-issues/build-orchestration/resolved/resolved-blocker-ki-bo-20260925-finalize-gate-accepts-agent-answers.md
related_code:
  - leafcutter-web/package.json
  - leafcutter-web/middleware.ts
  - leafcutter-web/app/api/
  - leafcutter-web/lib/data/repo.ts
  - kernel/interaction/submissions.py
  - kernel/interaction/ledger.py
  - kernel/contracts/interaction.py
  - kernel/contracts/task.py
  - kernel/persistence/run_store.py
  - kernel/adapters/cli.py
  - kernel/adapters/claude_code/SKILL.md
  - templates/skills/plan-feature/SKILL.md
  - scripts/port_registry.py
---

# ADR-085: Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs

## Status

| Field | Value |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Author** | adr-author, recording BrainCandy's decision of 2026-12-21 |
| **Deciders** | BrainCandy |
| **Supersedes** | None. Answers [ADR-078](ADR-078-plan-feature-pause-resume-runtime.md) Q2 for every route. |
| **Amended** | 2026-12-22 — Amendment 1 (adds §6 pause and resume, §7 archive: a person pauses a running run between nodes and resumes it through `leafcutter resume`; a paused run is waiting for a person with a `paused` marker and keeps its workspace; a person archives a finished run, which the runner hides from default lists and never deletes; Accepted). See [Amendment 1](amendments/ADR-085/amendment-1-pause-and-archive-runs.md). |
| **Amended** | 2026-12-25 — Amendment 2 (adds §8, input and send-back from Atlas, the terminal or a chat session: both go through the runner's command; a person's carry a channel proof; a session's always count as an agent's, within the three rounds; neither is ever an answer; Accepted). See [Amendment 2](amendments/ADR-085/amendment-2-input-and-send-back.md). |
| **Amended** | 2026-12-30 — Amendment 3 (adds §9, passed-on answers: a chat session may pass a person's answer on to a graph run with the person's own words; it is recorded under the channel `relayed`, a record and not a proof; cancelling stays the person's; Accepted). See [Amendment 3](amendments/ADR-085/amendment-3-passed-on-answers.md). |
| **Amended** | 2026-12-30 — Amendment 4 (adds §10, the order of work: a person may move entries of the order and set or take back their own "this before that" links in Atlas without the session cookie; the Origin and Host checks stay; starting, answering, cancelling and continuing keep the pairing; Accepted). See [Amendment 4](amendments/ADR-085/amendment-4-order-of-work-without-pairing.md). |

Everything §1-§5 requires is **planned**. Only code cited with a file and line exists today.

## Context

**The decision this follows from.** On 2026-12-21 BrainCandy chose ADR-078 option C for every
route: a standalone LangGraph graph that imports the kernel's interaction ledger and submission
check from one shared module. [ADR-084](ADR-084-langgraph-is-the-orchestration-runtime.md)
makes LangGraph the runtime. Graphs run as a plain Python process, host CLIs do the LLM work
inside nodes, and gates use `interrupt()` plus the kernel ledger.
[ADR-086](ADR-086-moving-every-route-onto-langgraph.md) orders the move off E2. The decider's
goal: "I can mostly control it via the Atlas frontend. This way we do not waste a ton of tokens
for an orchestrator to hand me the questions and approvals."

**Every question reaches the person through an LLM session today.**

- **Kernel route.** On `waiting_human` the session asks with AskUserQuestion, then writes the
  submission and runs `resume` itself (`kernel/adapters/claude_code/SKILL.md:44-50, 59-73`).
- **E2 routes.** These pause through [ADR-024](ADR-024-interactive-pause-resume.md) and
  `scripts/pause_store.py`. The session builds the resume answer
  (`templates/skills/plan-feature/SKILL.md:633-651`).

Each question and each answer costs a session turn. The person never sees a question next to
the drafts it concerns, although Atlas already renders AC records and product-truth flows
(`docs/architecture/components/atlas-frontend.md:37-48`).

**The person/agent split is self-declared on both routes.**

- `check_submission` accepts a human answer when `raw["actor"].get("kind")` equals the kind the
  packet expects (`kernel/interaction/submissions.py:127-131, 151-154`).
- `InteractionSubmission` only pairs `human_answer.v1` with `actor.kind == "human"`
  (`kernel/contracts/interaction.py:129-138`).
- `Actor` is a bare `{id, kind}` (`kernel/contracts/task.py:27-31`). A question's
  `required_actor_kind` is the literal `"human"` (`interaction.py:92`).
- The skill tells the session that also does host work to write
  `{"kind": "human", "id": "human:user"}` plus `"relayed_by": "claude_code"`
  (`SKILL.md:63-69`). `relayed_by` is an optional string nobody checks (`interaction.py:117`).
- `cancel --actor human:<id>` is a free-text flag (`kernel/adapters/cli.py:88-90`).
- The finalize merge-gate fix
  ([resolved KI-BO-20260925](../../known-issues/build-orchestration/resolved/resolved-blocker-ki-bo-20260925-finalize-gate-accepts-agent-answers.md),
  lines 79-84) accepts only `channel === "person"` (`templates/workflows-js/finalize-feature.js:350-362`).
  The session writes that field itself. A prose obligation is its only guard
  (`plan-feature/SKILL.md:653-673`).

Both routes catch an honest mistake. Neither stops a session that writes "human" or "person".
[ADR-060](ADR-060-source-of-truth-and-approval-authority.md) §2 creates a record only from a
human approver. Under a self-declared kind, that rule is only as strong as the session's honesty.

**Atlas today.**

- **Read-only.** It is "the read surface" over the AC and product-truth stores
  (`leafcutter-web/README.md:5`). Its three API routes are `GET` only (`app/api/diag/route.ts:5`,
  `app/api/drift-guard/route.ts:71`, `app/api/mock-toggle-check/route.ts:65`). Its middleware
  sets only the mock cookie (`middleware.ts:113-119`).
- **Not pinned to loopback.** `dev` and `start` run plain `next dev` / `next start` with no
  `--hostname` (`leafcutter-web/package.json:6, 8`). Commit `c4e510284` fixed an
  all-interface bind only in `scripts/port_registry.py`, whose probe now binds
  `_PROBE_HOST = "127.0.0.1"` (`port_registry.py:39, 241`). That commit did not touch Atlas.
- **Not shipped.** `scripts/build.py` and `config/package_boundary.json` never mention
  `leafcutter-web`. The boundary ships only `__init__.py`, `contracts` and `standalone_agent`
  of the kernel (`package_boundary.json:124-133`), so `kernel/interaction/` does not ship
  either. Atlas renders `LEAFCUTTER_REPO_ROOT`, else the parent of `leafcutter-web/`
  (`lib/data/repo.ts:13-37`).

## Decision

### 1. Atlas gains a run-control surface (planned)

1.1 Atlas MUST list every run in the run store. For each run it shows the route, the state
(running, waiting for a person, waiting for a host node, completed, failed, cancelled) and any
pending interaction.

1.2 Atlas MUST let a person start a route, answer a pending question or approval, cancel a run,
and continue a run whose process died without a pending question.

1.3 Atlas MUST show a pending question next to the artifacts it concerns. A kernel
`HumanQuestion` carries `subject_ids` and `relevant_evidence_ids` but no artifact path
(`interaction.py:80-93`). A route graph's gate payload MUST therefore name the repository paths
of the AC records or flow files it asks about. Atlas MUST link each path to the view it already
renders (`/atlas`, `/flows/<id>`).

1.4 Atlas MUST NOT import or run a graph in its own process. It MUST start and continue runs by
calling the graph runner's command line with a fixed argument list. The route name MUST come
from the runner's registry, never from free text.

### 2. Questions are read from the run store, never relayed by an LLM (planned)

2.1 The question shown MUST be the graph's own `interrupt()` payload as persisted in the run
store. The kernel already persists it (`kernel/scheduler/nodes_interaction.py:133`) under
`runs/<run_id>/{run.json, interactions/<id>.json, submissions/<id>.json}`
(`kernel/persistence/run_store.py:8-11`). ADR-084 §5.2 puts that layout, beside the checkpoint
database, in each run's directory `<operational_log_root>/runs/<run-id>/`. Atlas
MUST read these files read-only, and it MUST NOT open the checkpoint database for writing.

2.2 Every answer MUST enter through the one submission entry point, the ledger's
`submit_interaction` (`kernel/interaction/ledger.py:184-212`), reached through the runner's
resume command. Atlas MUST NOT write a ledger entry, a checkpoint or a run file itself.

2.3 An LLM session, host-CLI node or orchestrating agent MUST NOT carry a question or an answer
between the run store and the person.

2.4 A terminal fallback, `leafcutter answer` (working name), MUST exist for headless use. It
lists pending interactions, prints the full question, reads the answer interactively and submits
through §2.2. Every run MUST be answerable while Atlas is not running.

### 3. The channel an answer arrived through decides whether it is a person's (planned)

3.1 **Rule.** A person gate is a `HumanQuestion`, an approval or a cancel. It is satisfied only
by a submission that arrived through a **person channel**. There are exactly two: Atlas's answer
endpoint (`atlas`) and the interactive terminal command (`terminal`). `actor.kind`, `relayed_by`
and any submitter-written `channel` field MUST NOT count as evidence of a person.

3.2 **The graph records the channel.** Each accepted submission's ledger entry MUST record its
verified channel: `atlas`, `terminal`, `host_node` or `session`. An approver MUST be recorded as
human (ADR-060 §2) only when the approving channel is `atlas` or `terminal`. `check_submission`
MUST reject a human answer that has no verified person channel, with the new stable code
`channel_unverified`. The check runs after `actor_mismatch` and before the full-model parse.
Existing codes MUST NOT be renamed (`submissions.py:42-52`).

3.3 **Per-install answer key.** The first run of `leafcutter atlas` or `leafcutter answer` MUST
create 32 random bytes at `<user config dir>/leafcutter/answer.key` with mode `0600`. The key
file MUST NOT be under the repository, any workspace, the durable log root
([ADR-069](ADR-069-durable-log-root-for-workspaces.md)) or the run root. The kernel skill
grants sessions `Read` on the run root (`SKILL.md:6`).

3.4 **Channel proof.** A person-channel submission MUST carry `channel_proof =
HMAC-SHA256(key, run_id | interaction_id | expected_state_revision | channel |
sha256(canonical response))`. The submission service MUST recompute it and set the channel only
on a match. Only two callers compute a proof:

- Atlas's server-side answer handler, with channel `atlas`. The browser never receives the key.
- `leafcutter answer`, with channel `terminal`. It MUST refuse when stdin is not a TTY or when a
  known host-CLI environment marker is present.

3.5 **Atlas session.** Atlas's start, answer, cancel and continue endpoints MUST require an
`HttpOnly`, `SameSite=Strict` cookie. The cookie comes from a single-use pairing URL that
`leafcutter atlas` prints to the terminal of the person who started it. The endpoints MUST
reject any `Origin` or `Host` that is not Atlas's own loopback address (`127.0.0.1:<port>` or
`localhost:<port>`, §4.1). This blocks cross-site requests and DNS rebinding.

3.6 **Host-CLI nodes are denied the channel.** The node launcher MUST start every Claude Code
and Codex process with deny rules for reading the key path, for running `leafcutter answer` or
`leafcutter atlas`, and for network requests to Atlas's port. It MUST NOT give the process a TTY
or the key. Where a host can sandbox shell commands at the OS level, the launcher MUST turn that
on with the key path denied.

3.7 **Residual risk.** Agents run as the same OS user as the person. Tool deny rules are not a
security boundary. A shell-capable agent that sets out to defeat §3.3-§3.6 can still read the
key through an interpreter, scrape the pairing URL or drive a browser. The mechanism does two
things. It turns "write `human` into one field", which `SKILL.md:69` instructs today, into a
deliberate breach of an explicit deny rule that shows in the transcript. And it records the
channel of every answer. Stopping a determined same-user agent needs a separate OS user,
container or machine for host nodes. That is out of scope here.

### 4. Atlas binds localhost, and only the run-control API writes (planned)

4.1 Atlas MUST pass `--hostname 127.0.0.1` in both its dev script and its start script. It MUST
refuse a request whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>`, where
`<port>` is the port Atlas was started on. *Amended 2026-12-22 (BrainCandy):* `localhost:<port>`
is also accepted. A DNS-rebinding page always arrives with its own domain in `Host`, never with
`localhost`, so accepting it keeps the defence and keeps `http://localhost:<port>` working.

4.2 Atlas's write surface MUST be only the run-control API: start, answer, cancel and continue.
Every other route stays `GET`.

4.3 Atlas MUST NOT write repository files, AC records or product-truth files. Only the graph's
step scripts write the repository (ADR-084). Approved records still follow ADR-060 §3: the run
stages them and a person publishes them.

### 5. A Claude Code session can start and read a run, never answer it (planned)

5.1 A Claude Code or Codex session MUST be permitted to start a run and read its status. Start
and continue carry no decision, so they MUST NOT require a person channel.

5.2 A session MUST NOT answer a person gate or cancel a run. It holds no proof, so
`check_submission` rejects its human answer with `channel_unverified`.

5.3 The installed kernel skill MUST stop relaying (today it relays: `SKILL.md:44-50, 69`). Its
`allowed-tools` MUST list no answer path. On `waiting_human` it MUST tell the user to answer in
Atlas or with `leafcutter answer`. The installed settings MUST deny the key path and the answer
command.

### 6 and 7. Pause, resume and archive (planned)

Added by [Amendment 1](amendments/ADR-085/amendment-1-pause-and-archive-runs.md), which also widens
§1.1, §1.2, §3.1, §3.5, §4.2, §5.1 and §5.2. Where the two differ, the amendment applies.

### 8. Input and send-back from outside the run (planned)

Added by [Amendment 2](amendments/ADR-085/amendment-2-input-and-send-back.md), which also widens
§1.2, §3.5, §3.6, §4.2 and §5.1. Where the two differ, the amendment applies.

### 9. A passed-on answer

Added by [Amendment 3](amendments/ADR-085/amendment-3-passed-on-answers.md), which also widens
§2.3, §3.1, §3.2, §5.2 and §5.3. Where the two differ, the amendment applies.

### 10. The order of work (planned)

Added by [Amendment 4](amendments/ADR-085/amendment-4-order-of-work-without-pairing.md), which also widens
§1.2, §3.5 and §4.2. Where the two differ, the amendment applies.

## Consequences

### Positive

- Questions and approvals no longer cost session turns. The person reads the interrupt payload
  and answers at the source.
- Each gate appears next to the AC and product-truth drafts it concerns.
- ADR-078 Q2 gets one answer for every route. Attribution moves from a self-declared field to a
  verified, recorded channel, which gives ADR-060's "human approver" a mechanism.
- Headless use keeps working through the same ledger and the same check.

### Negative

- Atlas stops being read-only. It gains a write API, a cookie and a key: new attack surface,
  new tests.
- The protection is partial (§3.7). A determined same-user agent can still forge the channel.
- Atlas needs Node.js, a second runtime next to Python for adopters.
- A user who works only inside a Claude Code chat must switch to Atlas or a terminal to answer.

### Operational

- **Shipping is an open follow-up.** `build.py` does not deploy Atlas, `package_boundary.json`
  does not classify it, and `kernel/interaction/` is not shipped. Before adopters get §1-§3, a
  follow-up decision MUST settle whether Atlas and the shared interaction module ship. It must
  also settle how Atlas finds the consumer's repo and run store rather than the package clone.
- The key needs a rotation command and a recovery path for a lost key. Rotating invalidates
  unsubmitted proofs.
- Paused E2 runs under `.leafcutter/paused_runs/` are migrated or retired under ADR-086.
- The host-CLI environment markers (§3.4) and each host's deny-rule syntax (§3.6) MUST be
  recorded in the node launcher's reference doc when it is built.

## Alternatives

- **Status quo: a Claude Code session relays every gate.** Rejected. It spends a turn on every
  question and answer, the token cost the decider named. It also keeps the split self-declared
  (`SKILL.md:69`, `plan-feature/SKILL.md:653-673`).
- **Terminal only.** Rejected as the primary surface. A terminal cannot show a question beside
  the drafts, flows and mockups it concerns, and the person has to poll for gates. It stays as
  the fallback (§2.4).
- **Chat or notification channels (Slack, email, push).** Rejected for answers. Answers would
  leave the machine and return through a bot token or webhook that the same-user agent can read,
  so attribution gets no stronger. It also adds an external service. Notifications that only
  link into Atlas remain open to a later decision.
- **LangGraph Studio or Agent Inbox.** Rejected. Both speak a LangGraph API server's thread and
  interrupt model, not the kernel ledger and `check_submission`, so person channels would have to
  be rebuilt around them. Neither renders the AC or product-truth stores, so the person would
  need two UIs.
- **A separate OS user or container for host-CLI nodes now.** Rejected for now. It is the only
  mechanism that closes §3.7. But it needs per-platform setup (Linux, macOS, Windows/WSL) that a
  portable phase_1 install cannot assume. It is the escalation path if a forged channel is ever
  observed.
