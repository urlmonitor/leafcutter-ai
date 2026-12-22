---
title: "ADR-084: LangGraph Is Leafcutter's Orchestration Runtime; Host CLIs Do the LLM Work"
description: "Every Leafcutter route becomes a LangGraph graph run by a plain Python process; LLM work happens only inside nodes that launch the Claude Code or Codex CLI through the ADR-083 runner contract, deterministic steps call the shared step scripts directly, and run state lives in a SQLite checkpointer under the durable log root. No LLM orchestrates, so no tokens are spent relaying routing, questions and approvals. Amended 2026-12-22: §9 says how a failed node is handled and how a run is restarted."
type: "adr"
status: "active"
created: "2026-12-21"
last_updated: "2026-12-22"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - decision_kernel
  - build_pipeline
  - agent_registry
related_docs:
  - docs/architecture/adrs/ADR-078-plan-feature-pause-resume-runtime.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/architecture/adrs/ADR-030-dual-engine-workflow-support.md
  - docs/architecture/adrs/ADR-070-shell-runner-runs-workflow-shell-commands.md
  - docs/architecture/adrs/ADR-024-interactive-pause-resume.md
  - docs/architecture/adrs/ADR-069-durable-log-root-for-workspaces.md
  - docs/architecture/adrs/ADR-033-agent-model-tiers.md
  - docs/architecture/adrs/ADR-006-flatten-supervisor-chain.md
  - docs/architecture/adrs/ADR-055-capability-registry-starts-empty.md
related_code:
  - kernel/standalone_agent/runner.py
  - kernel/standalone_agent/cli.py
  - kernel/interaction/ledger.py
  - kernel/interaction/submissions.py
  - kernel/persistence/checkpointer.py
  - kernel/observability/tracer.py
  - templates/bin/leafcutter
  - scripts/build_phases_standalone_agent.py
  - scripts/knowledge/sink_resolution.py
  - config/codex_agent_compatibility.v1.json
---

# ADR-084: LangGraph Is Leafcutter's Orchestration Runtime; Host CLIs Do the LLM Work

## Status

| Field | Value |
|---|---|
| **Status** | Accepted 2026-12-21, with §9 added on 2026-12-22 (see "Amendment 2026-12-22") |
| **Date** | 2026-12-21 (accepted); 2026-12-22 (§9 added) |
| **Author** | adr-author, recording BrainCandy's decision |
| **Deciders** | BrainCandy |
| **Supersedes** | None as a whole. As [ADR-086](ADR-086-moving-every-route-onto-langgraph.md) moves each route, this ADR supersedes ADR-030, ADR-070 and ADR-024 for that route (see Consequences). |
| **Implementation** | Planned. Only the items marked "exists" in the Context table are built. Everything else here is planned work that needs its own ACs. |

### Amendment 2026-12-22

§1-§8 said that graphs own retries (§1.4, §2.5) but not what happens when a node fails for a reason a
retry cannot fix, or how a stopped run is started again. While planning the plan-feature graph,
BrainCandy asked for a named failure with its own handling per kind, and said that a person must be
able to restart a run. BrainCandy accepted the failure model on 2026-12-22. It is added as §9. §1-§8
are unchanged.

## Context

On 2026-12-21 BrainCandy chose [ADR-078](ADR-078-plan-feature-pause-resume-runtime.md) option C: a
standalone LangGraph graph that imports the kernel's interaction ledger and submission check from one
shared module and does not use the kernel decision scheduler. BrainCandy also widened the scope from
`/plan-feature` to every route. In their words, LangGraph is the base technology. It uses the Claude
Code CLI or the Codex (ChatGPT) CLI underneath for LLM work. They control runs mostly from the Atlas
frontend, so no LLM orchestrator spends tokens passing them questions and approvals.

**How routes run today.** Routes are E2 JavaScript bodies in `templates/workflows-js/`
([ADR-030](ADR-030-dual-engine-workflow-support.md)), for example `plan-feature.js` (3,071 lines) and
`build-feature.js` (3,513). Every shell command is an agent turn sent to `shell-runner`
([ADR-070](ADR-070-shell-runner-runs-workflow-shell-commands.md) §1), every gate is an agent turn, and
agents rebuild resume state from git ([ADR-024](ADR-024-interactive-pause-resume.md); ADR-078 Context).
Claude Code's hard depth-1 Agent-tool limit (ADR-006:32-34; ADR-033 §2.7) shapes every route.

**What already exists to build on** (verified on `origin/main` and the two open PRs):

| Piece | Where | State |
|---|---|---|
| One-specialist runner `run_assignment()` over `CapabilityInvocation` / `CapabilityResult` | `kernel/standalone_agent/runner.py:107` | exists; only `business-analyst` runs (`runner.py:38`) |
| Build-generated role catalog `role_catalog.json` | `kernel/standalone_agent/catalog.py:24,52-78` | exists |
| Provider dispatch: scripted and Claude Code run; Codex and any other name are refused, never falling back | `kernel/standalone_agent/providers.py:35-55,109-110` | exists; no Codex adapter |
| `leafcutter agent run <role> --provider claude\|codex\|scripted` | `kernel/standalone_agent/cli.py:44-63`; launcher `templates/bin/leafcutter:23` | exists; `agent run` is the only command |
| Deploy phase for the runner, launcher and its requirements file | `scripts/build_phases_standalone_agent.py:41-43` | exists |
| Claude Code CLI as a subprocess: no shell, `-p`, one turn, no tools, measured usage | `kernel/standalone_agent/ba/claude_host.py` (merged in PR #1517) | exists, business analyst only |
| One-node LangGraph wrapper around `run_assignment()` | `kernel/standalone_agent/graph_node.py` (PR #1513, `origin/fastlane/dk-700f-1`) | open PR |
| Optional graph requirements: `-r requirements-standalone-agent.txt` + `langgraph==1.2.12` | `templates/bin/requirements-standalone-graph.txt` (PR #1513) | open PR; no checkpointer pin |
| `interrupt()` pause in the kernel | `kernel/scheduler/nodes_interaction.py:22,133` | exists, kernel only |
| First-write-wins submission ledger, then `Command(resume=…)` | `kernel/interaction/ledger.py:3-13,184-212` | exists, kernel only |
| Submission check; a host result never answers a human question | `kernel/interaction/submissions.py:5-8,127-131,215-243` | exists, kernel only |
| `AsyncSqliteSaver` with strict allowlist serializer; `thread_id` = run id | `kernel/persistence/checkpointer.py:10,41-79` | exists |
| `Tracer` protocol, `NoOpTracer`, Langfuse tracer that degrades to a spool | `kernel/observability/tracer.py:43,77`; `langfuse_tracer.py:105-106` | exists |
| Step scripts answering with one JSON object on stdout | `commit_changes.py:525-533`, `worktree.py:310-339`, `approve_acs.py:471-494` | exists |
| Codex model per tier (haiku/sonnet/opus mapped to a Codex model and effort) | `config/codex_agent_compatibility.v1.json` (`models`) | exists |

**The interaction code is not importable on its own today.** `submit_interaction` takes the kernel's
`KernelRuntime` and `RunStorePort` (`ledger.py:35,184-192`). `check_submission` reads the scheduler's
state keys `interaction_queue`, `interactions`, `state_revision`, `work_items` and `run_id`
(`submissions.py:88-91,220-221`). `submissions.py:39` imports `kernel.capabilities.host.registry`. A
standalone graph that wants the same checks without copying them first needs the core moved out.

**Shipping and kernel limits.** `requirements-dev.txt:53-62` pins `langgraph==1.2.12` and
`langgraph-checkpoint-sqlite==3.1.1` under the comment "leafcutter-ai only, NOT shipped to adopter
projects". `docs/roadmap.json:148` says the kernel "lives in leafcutter-ai only; not shipped to
adopters". A kernel run refuses to start without a Jev credential (`kernel/service.py:141,220-223`).

**Cost of not deciding.** Every gate and shell step keeps costing an LLM turn, ADR-078 §2's frozen E2
work stays blocked, and the resume known issues listed in ADR-078 stay open.

## Decision

### 1. Every route is a LangGraph graph run by a plain Python process

1.1 Every route (plan-feature, build-feature, finalize, fast lane, quick-fix, commit and the rest)
MUST be implemented as a LangGraph `StateGraph` and run by a plain Python process. *(planned)*

1.2 The installed `leafcutter` launcher MUST gain `leafcutter run <route> …`, `leafcutter resume
<run-id>` and `leafcutter status <run-id>` next to the existing `leafcutter agent run`. These MUST
extend the one launcher at `templates/bin/leafcutter`. A second entry point MUST NOT be added.
*(planned; today the launcher only reaches `cli.main`, which accepts only `agent run`, cli.py:44-45)*

1.3 A run MUST be startable the same way from a terminal, from Atlas ([ADR-085](ADR-085-atlas-controls-runs.md))
and from a Claude Code session. A Claude Code session that starts a run MUST only call the CLI. It
MUST NOT relay node results, choose the next node or answer gates for the run.

1.4 No LLM acts as orchestrator. The graph owns routing, loops, retries and state. Edges MUST branch
only on typed state, such as a `CapabilityResult.status` or a step answer's `status`. They MUST NOT
branch on an agent's free text.

### 2. LLM work happens only inside agent nodes, through the ADR-083 runner contract

2.1 An agent node MUST make exactly one agent invocation through the
[ADR-083](ADR-083-standalone-agent-execution-and-context.md) contract: role from the installed role
catalog (`catalog.load_catalog`), one validated `CapabilityInvocation`, one `CapabilityResult`, the
same library entry as `run_assignment()`. A graph-only invocation or result type MUST NOT exist
(ADR-083 §1).

2.2 A live agent node MUST launch the Claude Code CLI or the Codex CLI as a subprocess. It MUST pass
an argument list with no shell, as `kernel/standalone_agent/ba/claude_host.py` does. An unavailable
provider MUST fail with a named reason and MUST NOT fall back to another provider
(`providers.py:51-55`). *(Claude adapter: exists for the business analyst. Codex adapter: planned.)*

2.3 Provider and model tier MUST come from configuration. The tier vocabulary follows ADR-033 §2.1.
The Codex resolution MUST come from `config/codex_agent_compatibility.v1.json`, as proposed in
`docs/analysis/standalone-cli-role-generation.md:86-104`. Graph code MUST NOT hard-code a model name.
*(planned: DK-700a-5-iv)*

2.4 Every agent MUST be callable both as a sub-graph from any graph and from the CLI as
`leafcutter agent run <role>`, under the one shared contract (DK-700a-5, DK-700f-1). *(planned)*

2.5 Graph-owned retries MUST use `attempt`, `input_fingerprint` and `Continuation` per ADR-083 §3.
Only a FAILED result with explicit retry permission is retried automatically.

2.6 Each node is its own operating-system process, so Claude Code's depth-1 Agent-tool limit no longer
limits how routes are composed. Graph nesting depth MUST NOT be capped to fit that limit. This answers
ADR-078 Q3.
The limit still applies to Agent-tool calls *inside* one agent's own CLI session.

### 3. Deterministic steps are Python nodes that call the step scripts directly

3.1 Every deterministic step MUST be a Python node that runs the shared step script as a subprocess
with an argument list and no shell, and parses the script's one JSON answer from stdout. Examples:
`templates/scripts/worktree.py`, `templates/scripts/commit_changes.py`,
`scripts/ac_store/approve_acs.py`. The node MUST branch on that answer's typed fields.

3.2 A deterministic step MUST NOT be routed through an agent. Graph routes MUST NOT use ADR-070's
`shell-runner` relay. `shell-runner` stays for E2 routes until ADR-086 retires them.

### 4. Human gates use `interrupt()` and the kernel's interaction core, imported and never copied

4.1 A gate node MUST pause with LangGraph `interrupt()`. Every resume value MUST pass the kernel's
submission check and be written to the first-write-wins ledger before the graph resumes, as
`ledger.py:9-13` orders it.

4.2 The submission check and the ledger MUST live in one shared module that both the kernel scheduler
and the standalone graphs import. They MUST NOT be copied into graph code. The scheduler-independent
core MUST be extracted from `kernel/interaction/` to make this possible (see the coupling facts in
Context). *(planned)*

4.3 How a person answers a gate, and how a person's answer is told apart from an agent's, is decided in
ADR-085.

### 5. Run state lives in a SQLite checkpointer under the durable log root

5.1 Every graph run MUST checkpoint through `kernel.persistence.checkpointer.open_checkpointer` (the
`AsyncSqliteSaver` with the strict serializer), with `thread_id` set to the run id. A second
checkpointer factory MUST NOT be written.

5.2 Each run MUST own one run directory, `<operational_log_root>/runs/<run-id>/`. It holds the
checkpoint database `checkpoints.sqlite` and the run-store files in the kernel's existing layout
(`run.json`, `interactions/<id>.json`, `submissions/<id>.json`; `kernel/persistence/run_store.py:8-11`),
so that ADR-085's Atlas surface can read pending questions without opening the database. The root
MUST be read through ADR-069 §6's location query (`sink_resolution.py --print-location root`,
`sink_resolution.py:179,277`). No new declaration key is added. *(planned)*

5.3 A run MUST outlive its workspace. `resume` MUST load state from the checkpoint. It MUST NOT
rebuild state by scanning git or the AC store.

### 6. Shipping: the graph runtime ships to adopters as a declared, install-relative dependency

6.1 `langgraph` and `langgraph-checkpoint-sqlite` MUST ship to adopters in an install-relative
requirements file, pinned to the same versions as `requirements-dev.txt:61-62`. The starting point is
`templates/bin/requirements-standalone-graph.txt` from PR #1513, which MUST gain the checkpointer pin.
This answers ADR-078 Q1. *(planned)*

6.2 The graph modules, the shared interaction core and that requirements file MUST be carried by a
build deploy phase. Every module and data file they read MUST be covered by the intra-package closure
guard (ADR-083 §7).

6.3 Legacy E2 routes MUST keep working on an install without these dependencies until ADR-086 retires
them.

### 7. These are standalone graphs, not the kernel decision scheduler

7.1 Route graphs MUST NOT run through `RunService` or the scheduler's routing, split and lifecycle
nodes. They MUST NOT need a Jev credential.

7.2 They reuse kernel *pieces*: contracts, the checkpointer, the interaction core, the tracer
protocol. They do not reuse the kernel *service*. Any move of route graphs onto kernel capabilities
or the scheduler belongs to `phase_kernel_3_workflows` and MUST be recorded in its own ADR.

### 8. Observability is optional

8.1 Graph nodes MUST emit traces through the kernel `Tracer` protocol (`tracer.py:43`).

8.2 Langfuse tracing (`LangfuseTracer`) MUST be used only when Langfuse is installed and configured.
Otherwise the run MUST use `NoOpTracer` (`tracer.py:77`). A missing or unreachable Langfuse MUST NOT
fail or block a run, and `langfuse` MUST NOT appear in the required graph requirements file.

### 9. Node failure and restart *(added 2026-12-22; planned)*

This section builds on ADR-083 §3 and on §2.5 above: the five result statuses are routed
distinctly, BLOCKED names its prerequisite, only a FAILED result with explicit retry permission is
retried automatically, and retries use `attempt`, `input_fingerprint` and `Continuation`.

9.1 No node failure MUST end a run for good. Every failure MUST be handled in exactly one of three
modes:

- **M1, automatic retry.** Only for a FAILED result with `retryable=true`, up to the retry limit
  (9.9). When the limit is used up, the failure MUST move to M2.
- **M2, failure gate.** A gate node (§4) lets the person decide: `retry`, `redraft`,
  `accept_partial` or `cancel`. The gate MUST offer only the answers 9.3 allows for the kind.
- **M3, restartable stop.** The run stops with status `failed` and `restartable=true`. The person
  fixes the environment, configuration or install, then runs `leafcutter resume <run-id>`.

9.2 Every failure MUST be recorded as one typed `NodeFailure` with the fields `node`, `kind`,
`code`, `attempt`, `input_fingerprint`, `handling`, `restartable`, `remedy`, `artifact_paths`,
`step_answer` and `provider`. Edges MUST branch on its typed fields (§1.4), never on error text.

9.3 The mode MUST follow from the failure kind:

| Failure | Mode |
|---|---|
| FAILED result, `retryable=true` | M1, then M2 once the retries run out |
| FAILED result, not retryable | M2 |
| PARTIAL result | M2, offering `accept_partial` |
| WAITING result | M2, offering only `redraft` or `cancel` |
| Admission `prerequisite_missing` | M2 |
| Output rejected for its content | M2, after one automatic redraft |
| Commit `hook_failed` | M2 |
| Rule check still failing after its redraft | M2 |
| Admission `role_unavailable`, `assignment_invalid` or `limit_exceeded` | M3 |
| Provider unavailable | M3, with no automatic retry and no fallback (§2.2); the person may switch provider in configuration |
| BLOCKED result | M3, naming its prerequisite |
| Commit `refused` (any `step_*` or `policy_*` code) | M3 |
| Unparseable or error answer from the worktree, approve, open-PR or rule-check step | M3 |
| Crash during a call: status `running` while the run lock is free | Resume re-runs the node (9.6) |

9.4 `leafcutter resume <run-id>` MUST be the only restart verb. It MUST NOT take `--from <step>` or
any other way to choose where to restart; it continues from the checkpoint (§5.3). Resume MUST run
`worktree ensure` again before any node. Before resuming, the person MAY change provider, model
tier, limits or environment, and MUST NOT change graph state.

9.5 A run MUST record the `graph_version` it started on. Resume MUST refuse by name, changing
nothing, unless the installed graph's version is exactly the recorded one.

9.6 Each agent-node attempt MUST write into its own folder `<stage>/attempt-<n>/` under the run
directory (§5.2) and MUST finish by writing `result.json` there atomically, as the completion
marker. The attempt number MUST be read from disk. On resume, an attempt whose `result.json` holds a
COMPLETED result MUST be adopted without running the agent again. An attempt without a marker MUST
be run again as the next attempt.

9.7 The run record (`run.json`, `RunRecord` in `kernel/persistence/base.py:52`) MUST gain the
fields `route`, `graph_version` and `failure` (the open `NodeFailure`, or none). A new `RunStatus`
value MUST NOT be added: a restartable stop is status `failed` with `failure.restartable=true`, and
it is not terminal.

9.8 When a gate's edit budget is used up, the gate MUST stay open and offer `approve`, `redraft`
and `cancel`. It MUST NOT end the run. This deliberately differs from the JS route, which aborts.

9.9 The M1 retry limit MUST be read from one configuration key, default 2. Graph code MUST NOT
hard-code it.

9.10 These runner prerequisites are owned by the runner ACs (DK-700), not by this ADR: stable error
codes on the three runner error types (`AdmissionError`, `ProviderUnavailableError`,
`OutputRejectedError`, `kernel/standalone_agent/errors.py`); `run_assignment()` returning typed
results other than COMPLETED, and publishing PARTIAL batches; `build_invocation` taking `attempt` and
`continuation`; and the runner's output folder allowed under the run directory (9.6).

## Consequences

### Positive

- No LLM tokens go to routing, gates or shell relays, and a waiting gate costs nothing.
- Resume loads a checkpoint, removing the git-scan resume failure class behind ADR-078's known issues.
- Graphs compose without the depth-1 limit, and Claude Code and Codex become interchangeable workers
  behind one contract. The BO-4500 step scripts are called directly.

### Negative

- Adopters get their first third-party runtime dependency and need Python 3.11+
  (`requirements-standalone-agent.txt:1`). The repo has two LangGraph hosts until phase_kernel_3.
- The interaction core (§4.2) has to be extracted before the first human gate ships. Skipping that
  brings back the "keep them in sync" drift ADR-078 describes.
- Each agent node starts a fresh CLI process: it pays start-up cost, has no session memory, and needs
  its context passed explicitly. Today one role runs, on the scripted and Claude Code providers.

### Operational

- **Per-route supersession.** As ADR-086 moves each route, that route stops being governed by
  [ADR-030](ADR-030-dual-engine-workflow-support.md) (E2 authoring),
  [ADR-070](ADR-070-shell-runner-runs-workflow-shell-commands.md) (shell-runner relay) and
  [ADR-024](ADR-024-interactive-pause-resume.md) (agent-relayed pause records). Those ADRs MUST be
  marked superseded route by route, or as a whole once the last E2 route is retired. This ADR does
  not edit them.
- **Roadmap follow-up.** `docs/roadmap.json:148` says the kernel is not shipped to adopters. Shipping
  kernel pieces (contracts, checkpointer, interaction core) with the graphs makes that statement out of
  date, so the roadmap needs an update. That is a follow-up and is not part of this ADR.
- ADR-083, which §2 binds to, was accepted on 2026-12-21, with §1 and §8 amended to match the built
  runner. Checkpoint databases build up under the log root and need a retention rule.

## Alternatives

- **A — keep and harden E2.** Rejected. The run state still lives nowhere the run can load it from.
  Every gate and shell step stays an LLM turn (ADR-070 §1), which is the token cost BrainCandy wants
  removed. The depth-1 limit keeps shaping every route.
- **B — move routes onto the kernel decision scheduler.** Rejected for now. Every kernel run needs a
  Jev credential (`service.py:220-223`), the kernel is not shipped (`roadmap.json:148`), and legacy
  agents would each need an ADR-055 `legacy_admission`. It stays the later destination under
  `phase_kernel_3_workflows`.
- **Claude Agent SDK as orchestrator.** Rejected. The next step would still be chosen by model turns,
  so orchestration still costs tokens. The SDK drives only Anthropic models, so Codex nodes could not
  be peers. Durable typed pause and resume would still have to be built on top.
- **One long Claude Code session as orchestrator.** Rejected. This is today's pattern, and the cost the
  decider wants gone: every routing step, question and approval passes through a paid session. That
  session is also bound by the depth-1 limit (ADR-006).
- **Another workflow engine (Temporal, Prefect, Dagster, Airflow).** Rejected. Each one needs a server
  or worker deployment that an adopter's repo does not have, or lacks an in-process
  `interrupt()`-and-resume over typed state. LangGraph is already pinned and in use in the kernel
  (`requirements-dev.txt:61-62`, `nodes_interaction.py:133`).
