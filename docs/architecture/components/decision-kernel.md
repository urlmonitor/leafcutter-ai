---
title: "Decision Kernel — Container Overview"
description: "Container-level overview of the Leafcutter decision kernel (kernel/): the client-independent run service, the fixed LangGraph scheduler, the Jev decision port, the new capability registry, native decision and research capabilities, the read-only retrieval adapter, cooperative Claude Code handoff, and Langfuse observability. Status: active (Stage 1 MVP built, phases P0-P10 of TICKET-20260930-KernelBootstrapV0)."
type: reference
status: active
flight_level: L2-Container
diagram_type: container
root: true
created: 2026-09-30
last_updated: 2026-10-10
components:
  - decision_kernel
related_docs:
  - docs/architecture/adrs/ADR-087-jev-first-host-fallback-template.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/analysis/2026-10-03-kernel-entity-context-concept.md
  - docs/architecture/adrs/ADR-064-persona-discovery-before-feature-planning.md
  - docs/analysis/2026-09-30-decision-kernel-design.md
  - docs/analysis/2026-09-30-decision-kernel-design-3-kernel-scheduler.md
  - docs/analysis/2026-09-30-leafcutter-kernel-spec-rev3.md
  - docs/architecture/adrs/ADR-052-capabilities-replace-agents-prompts-are-compiled.md
  - docs/architecture/adrs/ADR-053-intelligence-selection-deterministic-jev-llm-human.md
  - docs/architecture/adrs/ADR-054-process-representation-and-maturity-model.md
  - docs/architecture/adrs/ADR-055-capability-registry-starts-empty.md
  - docs/architecture/adrs/ADR-056-colony-memory-evidence-reinforcement.md
  - docs/architecture/adrs/ADR-057-colony-memory-store-optional-postgres.md
  - docs/architecture/adrs/ADR-058-langfuse-colony-history-scores-datasets.md
  - docs/architecture/adrs/ADR-059-decision-store-reviewable-yaml-records-now-graph-later.md
  - docs/architecture/adrs/ADR-060-source-of-truth-and-approval-authority.md
  - docs/architecture/adrs/ADR-061-identity-of-declared-and-learned-records.md
  - docs/architecture/adrs/ADR-065-colony-learned-statistics-neo4j-aggregates.md
  - docs/architecture/adrs/ADR-066-kernel-resolves-named-terms-and-finds-its-own-root.md
  - docs/architecture/adrs/ADR-067-kernel-splits-bundled-requests-into-approved-parts.md
  - docs/how-to/run-the-decision-kernel.md
  - docs/how-to/inspect-kernel-traces-with-langfuse-mcp.md
  - docs/analysis/2026-10-01-decision-kernel-v0-demo-report.md
related_code:
  - kernel/__init__.py
  - kernel/service.py
  - kernel/adapters/cli.py
  - kernel/adapters/claude_code/SKILL.md
  - kernel/adapters/codex/SKILL.md
tags:
  - decision-kernel
  - langgraph
  - jev
  - langfuse
---

# Decision Kernel — Container Overview

The decision kernel is a small, resumable runtime. It takes a free-form engineering goal,
enriches its context in one bounded read-only pass, and routes it to a registered capability
using Jev's bounded judgments. It gathers evidence through
native decision and research capabilities. Generative or human work goes out as explicit,
checkpointed handoffs. Every run ends in a typed terminal state with evidence and a Langfuse
trace.

Initial enrichment precedes intent, including on runs with an explicit output contract. The
`kernel.entity_context.recognize_entities` boundary recognizes repository glossary terms,
document and artifact categories, Python symbols and native artifact IDs in a permission-filtered
local index. It supplies compact owner-authored meanings, signatures and canonical references;
the selected capability retrieves task evidence after intent. The goal stays verbatim, with
caller claims, clarifications and meaning provenance in separate channels. Recognition makes
no Jev calls, performs no host work, and cannot authorize actions or choose user preferences.
Its checkpoint and `context.recognized` event precede intent assessment. Resumes reuse that
checkpoint; missing or stale indexes, disabled recognition and exhausted bounds remain explicit
outcomes, without a crawl or lexical fallback. Build the derived index explicitly with
`python -m kernel entities build --repository-root <path>` before running recognition.

The [entity-context concept](../../analysis/2026-10-03-kernel-entity-context-concept.md)
describes the implemented boundaries. The [forming flow](../../product-truth/flows/leafcutter/decision-forming.flow.json)
is the canonical product truth. [DK-300 requirements](../../acceptance-criteria/decision-kernel/DK-300-entity-context/DK-300.yaml)
link BA behavior, IT PO contracts and exact tests. Historical DK-200 requirements and
the legacy lexical enrichment API remain available for existing checkpoints and their tests;
fresh runs use entity recognition. Goals accept up to 16,000 characters.

That saved context also reaches native capability judgments, later canonical retrieval hints and
redacted host input artifacts. `kernel.entity_projection` adds explicit trust boundaries and
fits optional context into the exact serialized Jev request allowance, including questions.
It never enlarges the configured limit or rewrites the goal; trimming or omission is reported,
while the full snapshot remains checkpointed. Required fields that cannot fit are rejected
before a provider call. Data policy can withhold all repository meaning metadata from Jev and
host projections. The
[running guide](../../how-to/run-the-decision-kernel.md#context-before-intent) describes both the
isolated context eval and the paired live intent probe, including their limits.

It lives only in leafcutter-ai, as the top-level package `kernel/`. It is **not**
shipped to adopter projects.

**Status: active.** Stage 1 (the MVP) is built: phases P0-P10 are complete. The exit gate of
spec Rev 3 section 16 is proven by offline tests and one live run; the checklist, the live trace
references and the deferred work are in the
[V0 demo and run report](../../analysis/2026-10-01-decision-kernel-v0-demo-report.md). Stages 2-5
(later capabilities, a policy store, native replacements for host operations, colony memory) are
deferred and listed there.

Run it with [How to run the decision kernel](../../how-to/run-the-decision-kernel.md) and inspect
its traces with
[How to inspect kernel traces with the Langfuse MCP server](../../how-to/inspect-kernel-traces-with-langfuse-mcp.md).

```mermaid
flowchart LR
  CC[Claude Code or Codex skill] -->|run, resume, status, cancel JSON| CLI[CLI adapter]
  CLI --> SVC[RunService]
  SVC --> K[LangGraph kernel scheduler]
  K --> REG[(capability_registry.json)]
  K --> JEV[Jev port: langchain-typesafe]
  K --> CAP[decision and research graphs]
  CAP --> RET[repository retrieval adapter]
  K --> ST[(run root: sqlite checkpoints, run records, gaps)]
  K -.->|observations| LF[Langfuse Cloud]
  SVC -->|RunEnvelope: waiting_host or waiting_human| CC
```

Diagram parent: none (`root: true`). This overview is the entry point. The detailed design is
in [Decision Kernel V0 Design — Part 1](../../analysis/2026-09-30-decision-kernel-design.md).
The end-to-end flows, the context map (where Jev, the host LLM, workers and humans get their
context) and the learning loop are in
[Decision Kernel — Flows and Context](../diagrams/c2-007-decision-kernel-flows-overview.md). The
colony memory layer is in [Colony Memory](colony-memory.md).

## Decision lifecycle diagrams

These diagrams follow one decision from your question to a published record that later runs
reuse as precedent. Each is a child of the design map above.

| Diagram | Shows |
|---|---|
| [Decision forming round](../diagrams/c3-024-decision-kernel-flows-forming-round.md) | One round from your question to the ranked options, with the budget-reserve exit |
| [Decision states](../diagrams/c3-025-decision-kernel-flows-decision-states.md) | Proposed, approved, ranked and resolved, the re-rank loop and the no-answer exit |
| [Record staging](../diagrams/c3-026-decision-kernel-flows-record-staging.md) | How a human-approved decision is staged in the run folder and announced with its publish command |
| [Record publishing](../diagrams/c3-027-decision-kernel-flows-record-publishing.md) | `decisions publish`, its checks and exit-3 stops, then commit, review and merge |
| [Record lifecycle](../diagrams/c3-028-decision-kernel-flows-record-lifecycle.md) | Staged, published (in review, then merged), kept staged or superseded |
| [Precedent and reuse](../diagrams/c3-029-decision-kernel-flows-precedent-reuse.md) | How an earlier record is found, judged, cited and offered for reuse |

## Exposed interfaces

Registered in `docs/components.json` under `decision_kernel.exposed_interfaces`:

| Interface | Where | Contract |
|---|---|---|
| CLI | `python -m kernel <run\|resume\|status\|cancel\|gaps\|decisions\|install-skill>` | One JSON document on stdout; exit 0 envelope, 2 usage, 3 rejected, 4 unknown run, 5 internal |
| RunService API | `kernel/service.py` | `start_run`, `resume_run`, `get_run`, `cancel_run`, `list_gaps` |
| `/leafcutter` skill | `kernel/adapters/claude_code/SKILL.md` | Transport-only Claude Code skill installed by `install-skill` |
| `$leafcutter` skill | `kernel/adapters/codex/` | Transport-only Codex skill, explicit-only policy and prefix rules installed by `install-skill --host codex` ([how-to](../../how-to/run-the-decision-kernel-from-codex.md)) |

## Containers

| Container | Responsibility | Design |
|---|---|---|
| Claude Code or Codex skill + CLI | Transport only. It forwards the goal, presents questions and results, and does exactly the host work requested. | [part 5](../../analysis/2026-09-30-decision-kernel-design-5-client-observability.md) |
| RunService | Client-independent API: `start_run`, `resume_run`, `get_run`, `cancel_run`. Validates submissions and keeps resume idempotent. | [part 5](../../analysis/2026-09-30-decision-kernel-design-5-client-observability.md) |
| Kernel scheduler | A fixed LangGraph with dynamic work items: routing, dispatch, validation, continuation, guards, finalization. | [part 3](../../analysis/2026-09-30-decision-kernel-design-3-kernel-scheduler.md) |
| Capability registry | New `config/capability_registry.json`, empty at start. Legacy agent and skill registries are never routed ([ADR-055](../adrs/ADR-055-capability-registry-starts-empty.md)). | [part 2](../../analysis/2026-09-30-decision-kernel-design-2-contracts-registry-config.md) |
| Jev port | Bounded, batched classification through `langchain-typesafe`. Uncertainty is treated as data. | [part 4](../../analysis/2026-09-30-decision-kernel-design-4-jev-and-capabilities.md) |
| Capabilities | Native `decision` and `research` graphs, the `retrieve.repository` adapter, and `host.*` handoffs. | [part 4](../../analysis/2026-09-30-decision-kernel-design-4-jev-and-capabilities.md) |
| Decision store | `kernel/memory/`: the `ColonyMemory` port, file and null backends, the decision record, validation, the generated index and `decisions publish`. Approved decisions are filed under `docs/decisions/` and reused as precedent. | [ADR-059](../adrs/ADR-059-decision-store-reviewable-yaml-records-now-graph-later.md) |
| Run root | `.leafcutter/kernel/`: checkpoints, run records, artifacts, interaction ledger, capability gaps. | [part 3](../../analysis/2026-09-30-decision-kernel-design-3-kernel-scheduler.md) |
| Observability | Langfuse v4 traces that stay continuous across process restarts, correlation IDs on every observation, and redaction. | [part 5](../../analysis/2026-09-30-decision-kernel-design-5-client-observability.md) |

## Decisions

| ADR | Decides |
|---|---|
| [ADR-052](../adrs/ADR-052-capabilities-replace-agents-prompts-are-compiled.md) | The contract-driven capability, not the agent, is the unit of work. Prompts are compiled outputs of a deterministic invocation compiler. |
| [ADR-053](../adrs/ADR-053-intelligence-selection-deterministic-jev-llm-human.md) | Which mechanism answers each check: deterministic code, Jev, an LLM or a human. |
| [ADR-054](../adrs/ADR-054-process-representation-and-maturity-model.md) | How process knowledge is held (workflow, policy/checklist or LLM-guided) and how it matures. |
| [ADR-055](../adrs/ADR-055-capability-registry-starts-empty.md) | The capability registry starts empty. Legacy agents and skills enter only by recorded decision. |
| [ADR-056](../adrs/ADR-056-colony-memory-evidence-reinforcement.md) | Colony memory: paths gain evidence from verified outcomes, never from usage alone. Decisions carry outcomes, and capability gaps drive what gets built next. V0 records the prerequisites only. |
| [ADR-057](../adrs/ADR-057-colony-memory-store-optional-postgres.md) | The colony memory store is optional plain PostgreSQL behind a `ColonyMemory` port with a Null implementation. Enabled by `LEAFCUTTER_COLONY_DB_URL`. Store technology superseded by [ADR-065](../adrs/ADR-065-colony-learned-statistics-neo4j-aggregates.md). See [colony-memory.md](colony-memory.md). |
| [ADR-058](../adrs/ADR-058-langfuse-colony-history-scores-datasets.md) | Langfuse is the colony history: every node traced, decisions scored, datasets as regression memory. |
| [ADR-059](../adrs/ADR-059-decision-store-reviewable-yaml-records-now-graph-later.md) | Decision store: human-approved decisions are filed as YAML records under `docs/decisions/` behind a `ColonyMemory` port and reused as precedent; a graph backend can replace the files later. |
| [ADR-060](../adrs/ADR-060-source-of-truth-and-approval-authority.md) | Git is canonical for published records; only a human approval creates a record; the kernel never writes the repository during a run; precedent is evidence, not authority. |
| [ADR-061](../adrs/ADR-061-identity-of-declared-and-learned-records.md) | Existing ids stay; decisions get a kernel-minted `dec-<16hex>` id; a record is keyed by (repository_id, kind, id). |
| [ADR-065](../adrs/ADR-065-colony-learned-statistics-neo4j-aggregates.md) | Learned colony statistics live in Neo4j as derived aggregates updated after specific actions, behind ADR-059's `ColonyMemory` port; supersedes ADR-057's PostgreSQL store in part. |
| [ADR-067](../adrs/ADR-067-kernel-splits-bundled-requests-into-approved-parts.md) | A request that bundles several questions is split into 2 to 5 person-approved parts by the host operation `host.decompose_goal` (schemas `goal_decomposition_request.v1`, `goal_decomposition.v1`, `decomposition.v1`, `split_answer.v1`). Endings are keyed on the routing trigger, and `split.enabled` is staged off on main until the gate and part runs land (dec-9925ebf1895222f4). Not built yet (DK-400). |

## Specification

Revision 3 (30 September 2026), in-tree copy:
[part 1](../../analysis/2026-09-30-leafcutter-kernel-spec-rev3.md) (goal and MVP boundary)
through [part 8](../../analysis/2026-09-30-leafcutter-kernel-spec-rev3-8-audit-links-handoff.md).
