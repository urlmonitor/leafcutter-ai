---
title: "ADR-084 Amendment 2 — Run state stays in SQLite; Neo4j is a derived run index; the checkpointer sits behind one port"
description: "Full text of Amendment 2 (2026-12-21) to ADR-084. It is part of ADR-084, not a separate ADR. The SQLite checkpointer and the run-store files under the durable log root stay the only canonical run state and make runs visible across every worktree of a project on one machine; Neo4j becomes a derived, rebuildable index of runs, steps, ACs, files and decisions that no run ever needs; and graphs reach the checkpointer through one port so a shared server store can replace SQLite later without changing graphs."
type: "adr"
status: "active"
created: "2026-12-21"
last_updated: "2026-12-22"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - decision_kernel
  - knowledge_system
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/ADR-062-standalone-knowledge-retrieval.md
  - docs/architecture/adrs/ADR-065-colony-learned-statistics-neo4j-aggregates.md
  - docs/architecture/adrs/ADR-069-durable-log-root-for-workspaces.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900.yaml
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900e.yaml
related_code:
  - kernel/persistence/checkpointer.py
  - kernel/persistence/run_store.py
  - kernel/persistence/base.py
  - templates/bin/requirements-standalone-graph.txt
  - requirements-dev.txt
---

# ADR-084 Amendment 2 — 2026-12-21 — Run state stays in SQLite; Neo4j is a derived run index; the checkpointer sits behind one port

> This is the full text of an amendment to
> [ADR-084: LangGraph Is Leafcutter's Orchestration Runtime](../../ADR-084-langgraph-is-the-orchestration-runtime.md).
> It is part of ADR-084, not a separate ADR, and has no ADR number of its own. It extends
> ADR-084 §5 (run state). It does not change where canonical run state lives.

| Field | Value |
|---|---|
| Amends | Adds A2.1–A2.6 to ADR-084 §5. §5.1–§5.3 stand unchanged; A2.5 states how §5.1's single factory is reached. §6.1 gains one exclusion (A2.4). |
| Status | Accepted (decision taken by BrainCandy on 2026-12-21 after a research pass, including the derived rules in A2.3 and the network-filesystem note) |
| Date | 2026-12-21 |
| Deciders | BrainCandy (hybrid store, project-wide run visibility across worktrees, both 2026-12-21) |
| Driven by | The `DK-900` tree ([DK-900](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900.yaml) "Get the same work done for a fraction of the model usage"; [DK-900e](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900e.yaml) "Start, follow and answer any run the same way, whether an agent or a screen drives it") |
| Supersedes this ADR? | No. ADR-084's decisions all stand. |

## Context

The DK-900 work needs two things ADR-084 §5 does not yet say:

1. **Project-wide visibility.** BrainCandy requires that a CLI or Atlas screen sees the runs of
   *every* worktree of a project, not only the worktree it is started in (decision of
   2026-12-21). DK-900e asks that an agent, the browser and the terminal all see the same run in
   the same state.
2. **Graph queries over run history.** Questions such as "which runs touched this file", "which ACs
   did this run change" and "which decision came out of which gate" are link questions. The run
   store answers them only by scanning files.

**What exists** (verified on this branch):

| Piece | Where | Fact |
|---|---|---|
| Checkpointer factory | `kernel/persistence/checkpointer.py:54-79` | `open_checkpointer(run_root)` opens `checkpoints.sqlite`, enables WAL, uses the strict allowlist serializer; `thread_id` is the run id (`:10`). Only caller today: `kernel/service_session.py:146`. |
| Run store | `kernel/persistence/run_store.py:8-14,61,132` | `FileRunStore` keeps `runs/<run_id>/{run.json,events.jsonl,interactions/,submissions/}` under a run root; `list_run_ids()` lists them; cross-process cancel/resume is covered by an OS file lock. |
| Run-store port | `kernel/persistence/base.py:86` | `RunStorePort` Protocol. There is no checkpointer port yet. |
| Shared log root | [ADR-069](../../ADR-069-durable-log-root-for-workspaces.md) §3, §6 | Every worktree inherits the main install's `operational_log_root`; ADR-084 §5.2 puts run directories under it. |
| LangGraph pins | `requirements-dev.txt:61-62` | `langgraph==1.2.12`, `langgraph-checkpoint-sqlite==3.1.1` (PyPI latest: 3.2.0, 2026-12-10). |
| Neo4j already in use | `requirements-dev.txt:70-71`; `.github/workflows/ci.yml:679-715` | `neo4j==6.0.3` driver; three `neo4j:5.26-community` service containers for the knowledge gates. |
| Neo4j's role so far | [ADR-062](../../ADR-062-standalone-knowledge-retrieval.md); [ADR-065](../../ADR-065-colony-learned-statistics-neo4j-aggregates.md) §2 | Git is canonical; direct Neo4j writes do not become canonical memory; backend-off operation needs no Neo4j (ADR-062). Aggregates are derived, rebuildable, never canonical and never workflow state; "the kernel MUST NOT checkpoint to the store or resume from it" (ADR-065 §2). |
| Offline rule | [ADR-083](../../ADR-083-standalone-agent-execution-and-context.md) §7 | "The explicit-input baseline must work without JEV, Neo4j or an active LangGraph service." (ADR-083 was accepted on 2026-12-21.) |

**Research pass (2026-12-21) on a graph-database run store:**

- Neo4j has no embedded Python mode. It runs as a JVM server; the Community Edition is GPL v3
  (https://neo4j.com/licensing/).
- `langchain-neo4j` 0.11.0 (PyPI, 2026-10-09, MIT, still 0.x) ships `Neo4jSaver` and
  `AsyncNeo4jSaver`. Their source (`langchain_neo4j/checkpoint/base.py:116`, `aio.py:227-236`)
  stores channel values as serialized `blob` properties, the same opaque payloads SQLite holds. A
  run↔AC↔file↔decision graph would still have to be modelled as its own nodes.
- `langgraph-checkpoint-postgres` 3.3.0 (PyPI, 2026-12-10) is the maintained server-backed saver.

**Cost of not deciding.** Without this amendment, DK-900e's project-wide view has no stated source,
and the open question "should runs live in Neo4j" keeps returning. That would contradict ADR-065 §2
and ADR-083 §7.

## Decision

### A2.1 Canonical run state is unchanged

The kernel checkpointer (`open_checkpointer`, `thread_id` = run id) and the run-store files in
`<operational_log_root>/runs/<run-id>/` MUST stay the only canonical state of a graph run, as ADR-084
§5.1–§5.3 say. Resume, routing and gate answers MUST read only these records.

### A2.2 Runs are visible across all worktrees of a project through the shared root

Every worktree of a project on one machine MUST resolve the same `operational_log_root` through
ADR-069 §3 and §6. Listing, following and answering runs (the `leafcutter status` / `resume` commands
of ADR-084 §1.2, Atlas per [ADR-085](../../ADR-085-atlas-controls-runs.md), DK-900e) MUST read the
run directories under that root. They MUST NOT use a per-worktree store or the Neo4j index. A run
started in one worktree MUST be listable, followable and answerable from any other worktree of the
same project.

### A2.3 Neo4j holds a derived, rebuildable index of runs

Leafcutter will project runs, steps, ACs, files and decisions, and the links between them, into Neo4j
as a derived index. This is the same role ADR-062 and ADR-065 give Neo4j.

- The projection MUST read only canonical records: the run-store files (`run.json`, `events.jsonl`,
  `interactions/`, `submissions/`), the AC store and Git. It MUST NOT deserialize checkpoint blobs.
- Each projected node MUST carry its canonical id (run id, step name within the run, AC id,
  repository-relative path, decision id). The index MUST NOT mint ids of its own.
- The index MUST be rebuildable in full from those records. Deleting it MUST lose no data.
- The index MUST NOT be canonical and MUST NOT be workflow state. A graph node MUST NOT read it
  to resume, route or answer a gate.
- The projection MUST run as its own idempotent step outside graph execution. A graph run MUST NOT
  wait for it or fail because of it.
- The projection MUST reach Neo4j through ADR-062's connection settings (`LEAFCUTTER_NEO4J_*`) and
  the existing `neo4j` driver pin.

### A2.4 Running a graph never needs Neo4j

Starting, running, resuming, listing and answering a graph run MUST work with no Neo4j configured or
reachable. This is ADR-083 §7's offline rule, extended to the run index. With no Neo4j configured,
the index reports itself as disabled. An unreachable Neo4j MUST be reported as unavailable, which is
distinct from an empty result (ADR-062). `neo4j` MUST NOT appear in the required graph requirements
file of ADR-084 §6.1 (`templates/bin/requirements-standalone-graph.txt`).

### A2.5 The checkpointer is reached through one port

Graph code MUST obtain its saver only through the one factory of ADR-084 §5.1. It MUST depend only on
LangGraph's `BaseCheckpointSaver` interface. Graph modules MUST NOT import `AsyncSqliteSaver`,
`aiosqlite` or `sqlite3`. The strict allowlist serializer (`build_serializer`) MUST apply to every
backend behind that factory. A future backend is added *inside* the one factory and is chosen by
configuration. This does not break §5.1's rule against a second factory.

### A2.6 A shared server store is a later option, not adopted now

A cross-machine mode can later swap SQLite for a server-backed saver (`langgraph-checkpoint-postgres`
or `langchain-neo4j`'s `Neo4jSaver`) behind A2.5's port without changing any graph. That swap is not
adopted. It MUST be recorded in its own amendment or ADR before any graph uses it. No Postgres or
`langchain-neo4j` dependency is added by this amendment.

## Consequences

### Positive

- DK-900e's single view of all runs has one source: the shared run root. No new store is needed.
- Link queries across run, AC, file and decision become graph queries. They run on the Neo4j already
  used for knowledge, with no new database technology.
- Offline and adopter installs keep working with only SQLite. Neo4j stays an optional add-on.
- Moving to a server store later changes one factory, not every graph.

### Negative

- The index lags the canonical records until the projection runs. Screens that need live state MUST
  read the run root, not the index.
- Visibility ends at the machine boundary. Two developers, or one developer on two machines, do not
  see each other's runs until A2.6 is adopted.
- `open_checkpointer` takes a run-root `Path` today. That signature is shaped for SQLite, so a server
  backend will need its connection resolved behind the factory.
- The projection is new code with its own schema, and it has to be kept in step with the run-store
  layout.

### Operational

- `requirements-dev.txt:62` pins `langgraph-checkpoint-sqlite==3.1.1`, and PyPI has 3.2.0 since
  2026-12-10. Bumping it is a separate change and is not part of this amendment.
- Several processes from different worktrees can open the same run's `checkpoints.sqlite`. WAL mode
  (`checkpointer.py:74`) and the run-store file lock (`run_store.py:12-14`) cover this on one machine.
  Network filesystems are not supported for the run root.
- The retention rule ADR-084 Operational asks for also covers the index: pruning a run directory MUST
  be followed by a projection rebuild or a matching delete.
- A2.4 relies on ADR-083 §7's offline rule. ADR-083 was accepted on 2026-12-21.

## Alternatives

- **Neo4j as the canonical run store (`Neo4jSaver` as the checkpointer).** Rejected. Every graph run
  would need a JVM server, which breaks ADR-083 §7 and ADR-065 §2 ("the kernel MUST NOT checkpoint to
  the store or resume from it"). Neo4j has no embedded Python mode. The Community Edition is GPL v3.
  `langchain-neo4j` is still 0.x (0.11.0). Its saver also stores checkpoints as opaque blobs, so the
  link graph would have to be modelled as its own nodes anyway.
- **Postgres saver as the canonical store now.** Rejected for now. It adds a required server to every
  install for a cross-machine need nobody has yet. A2.5 keeps it one factory change away (A2.6).
- **One SQLite file per worktree, as today.** Rejected. Runs in other worktrees stay invisible, which
  fails BrainCandy's all-worktrees requirement. A run's state would also go with its worktree,
  against ADR-084 §5.3.
- **SQLite and files only, with no graph index.** Rejected. Link questions would need file scans over
  every run directory. That is the gap this amendment closes, and Neo4j is already in use for exactly
  that kind of derived view.

## References

- [ADR-084](../../ADR-084-langgraph-is-the-orchestration-runtime.md) §5, §6.1, §1.2: amended text.
- [ADR-062](../../ADR-062-standalone-knowledge-retrieval.md), [ADR-065](../../ADR-065-colony-learned-statistics-neo4j-aggregates.md) §2: Neo4j's derived role.
- [ADR-069](../../ADR-069-durable-log-root-for-workspaces.md) §3, §6: shared log root.
- [ADR-083](../../ADR-083-standalone-agent-execution-and-context.md) §7: offline rule.
- [ADR-085](../../ADR-085-atlas-controls-runs.md), [ADR-086](../../ADR-086-moving-every-route-onto-langgraph.md).
- PyPI: `langgraph-checkpoint-sqlite` 3.2.0 and `langgraph-checkpoint-postgres` 3.3.0 (both
  2026-12-10); `langchain-neo4j` 0.11.0 (2026-10-09). Neo4j licensing: https://neo4j.com/licensing/.
