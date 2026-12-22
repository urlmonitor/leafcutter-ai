---
title: "ADR-083: Standalone Agent Execution and Separable Context"
description: "Accepted 2026-12-21, amended to match the built runner: a portable single-specialist runner reuses the kernel's CapabilityInvocation/CapabilityResult contract types without the decision scheduler, with its own executor, admission and read budget because the kernel's executor seam does not ship. Context preparation and the eval harness stay separately measurable and are planned. Shipped install-relative to any consumer and provable offline."
type: adr
status: active
created: "2026-12-20"
last_updated: "2026-12-21"
deciders:
  - Hendrik
components:
  - decision_kernel
  - ac_store
  - knowledge_management
related_docs:
  - docs/architecture/adrs/ADR-064-persona-discovery-before-feature-planning.md
  - docs/architecture/adrs/ADR-062-standalone-knowledge-retrieval.md
  - docs/architecture/adrs/ADR-052-capabilities-replace-agents-prompts-are-compiled.md
  - docs/architecture/adrs/ADR-055-capability-registry-starts-empty.md
  - docs/architecture/adrs/ADR-053-intelligence-selection-deterministic-jev-llm-human.md
  - docs/architecture/adrs/ADR-054-process-representation-and-maturity-model.md
  - docs/architecture/adrs/ADR-013-portable-skill-script-deployment-boundary.md
  - docs/architecture/components/decision-kernel.md
  - docs/how-to/run-the-decision-kernel.md
  - docs/analysis/agent-execution-context-consumers.md
  - docs/analysis/agent-execution-context-prerequisites.md
related_code:
  - kernel/contracts/work.py
  - kernel/contracts/capability.py
  - kernel/capabilities/base.py
  - kernel/scheduler/nodes_execute.py
  - kernel/adapters/cli.py
  - kernel/context_enrichment.py
  - kernel/contracts/context.py
  - kernel/providers/fakes.py
  - scripts/run_kernel.py
  - kernel/standalone_agent/runner.py
  - kernel/standalone_agent/providers.py
  - kernel/standalone_agent/read_budget.py
  - kernel/standalone_agent/graph_node.py
  - kernel/standalone_agent/cli.py
  - scripts/build.py
  - scripts/build_referential_integrity.py
  - config/package_boundary.json
  - requirements-dev.txt
---

# ADR-083: Standalone Agent Execution and Separable Context

## Status

| Field | Value |
|---|---|
| Status | Accepted 2026-12-21, with §1 and §8 amended to match the runner that was built (see "Amendment 2026-12-21") |
| Date | 2026-12-20 (proposed); 2026-12-21 (accepted) |
| Author | Delegated planning author, recording the user's feature direction |
| Supersedes | None |
| Implementation | **Exists:** the runner (`kernel/standalone_agent/runner.py`), the build-generated role catalog, `leafcutter agent run`, the thin LangGraph node (`graph_node.py`), the scripted and Claude Code providers, and the shipped install (`config/package_boundary.json` `standalone-agent-runtime`). One role runs: `SUPPORTED_ROLES = ("business-analyst",)` (`runner.py:38`). **Planned:** context preparation (§4), on-demand retrieval, the eval harness (§6) and a Codex adapter (`providers.py` refuses `codex`). |

### Amendment 2026-12-21

The runner was built before this ADR was accepted, and two MUST rules did not match it:

- §1 required execution through `CapabilityExecutor.ainvoke` and the `nodes_execute` seam. The
  runner instead calls its provider directly (`runner.py:174`, `providers.run_provider`). It reuses
  only the contract types `CapabilityInvocation` and `CapabilityResult` (`runner.py:24-25`).
- §8 required reuse of the kernel's `Admission` and `BudgetPort`. The runner has its own admission
  errors (`errors.py:20`) and its own read-count budget (`read_budget.py`, `ReadLedger`).

The seam could not ship. `nodes_execute.py` and `capabilities/base.py` import `kernel.config`,
`kernel.memory`, `kernel.observability`, `kernel.persistence`, `kernel.providers`,
`kernel.registry` and `kernel.scheduler`. The package boundary ships only `kernel/__init__.py`,
`kernel/contracts` and `kernel/standalone_agent` (`package_boundary.json:125-134`). BrainCandy chose
to amend the ADR to what was built, rather than move the runner onto the seam. §1 and §8 below are
rewritten. §4 and §6 are unchanged and marked planned.

## Context

The user wants an installer of Leafcutter, in an **unrelated repository**, to run a single
specialist from the CLI — via Claude Code or Codex — with explicitly supplied context alone,
under one versioned contract, optionally under eval, or through a thin LangGraph node. The
consumer discovery that ADR-064 requires precedes this decision and is recorded in
[the consumer catalog](../../analysis/agent-execution-context-consumers.md); its planned
evaluation cases (`EVAL-A … EVAL-N`) are the traceable usage this ADR's design must serve.

The kernel already carries the parts this reuses, verified at
`HEAD=faf3050ca367ee67888307e11e835709beb61afb`:

- A **single normalised execution boundary** — `CapabilityExecutor.ainvoke(invocation,
  ctx)` with a frozen `ExecutionContext` of read-only dependencies — in
  `kernel/capabilities/base.py`. An executor sees only its validated invocation plus
  read-only runtime deps; it cannot call peers or mutate run state.
- The **invocation and result contracts**: `CapabilityInvocation`
  (`kernel/contracts/work.py`) carries validated input, `input_fingerprint`, `versions`,
  `attempt`, and an optional `Continuation`; `CapabilityResult`
  (`kernel/contracts/capability.py`) normalises every outcome to five statuses
  (`completed/waiting/partial/blocked/failed`) whose lifecycle invariants are enforced by
  Pydantic validators — a BLOCKED result MUST name its unmet prerequisite, a WAITING result
  MUST carry both `requests` and `continuation_state`.
- The **single-invocation worker seam** `nodes_execute.execute`: resolve the bound executor,
  run it under a timeout, and return exactly one result, never raising. This is the exact
  seam a scheduler-free runner reuses; it already runs *without* the routing, split,
  interaction, and lifecycle nodes.
- A **CLI** (`kernel/adapters/cli.py`, `python -m kernel`) with
  `run | resume | status | cancel | gaps | decisions | entities | install-skill`, where
  `install-skill --host {claude_code,codex}` already targets both hosts the brief names, and
  a `gaps` surface that reports demand without a run.
- A **deterministic context-enrichment** step (`kernel/context_enrichment.py` →
  `EnrichedContext` in `kernel/contracts/context.py`) that gathers bounded, hashed, redacted
  excerpts, needs no resolved intent and no Jev call, and reports `status` ∈
  {gathered, no_evidence, partial, unavailable, disabled} with a `limitations` list.
- An **offline Jev assessment fake** (`kernel/providers/fakes.py`, `ScriptedJev`) for eval.

The cost of *not* deciding is already on the record. `requirements-dev.txt` (lines 53–68)
declares the kernel runtime dependencies with the in-repo comment *"kernel/ — leafcutter-ai
only, NOT shipped to adopter projects by build.py."* `scripts/build.py` and
`scripts/build_phases.py` contain **zero** references to `kernel`;
`config/package_boundary.json` has **zero** kernel entries; and `scripts/run_kernel.py` is a
dev-tree launcher scoped to the source tree. The existing executor seam remains internal to the producer checkout — the portable, self-onboarding outcome the roadmap names cannot
be met for this subsystem without a packaging decision.

This decision reuses the standalone-boundary pattern already set by
[ADR-062](ADR-062-standalone-knowledge-retrieval.md) (a separately importable, executable
subsystem injected through the existing capability mechanism, with kernel-owned lifecycle,
identity, permission, budget, and observability remaining authoritative) and the capability
model of [ADR-052](ADR-052-capabilities-replace-agents-prompts-are-compiled.md) and
[ADR-055](ADR-055-capability-registry-starts-empty.md).

```mermaid
flowchart TD
  subgraph Consumer["Consumer install (unrelated repo, no source checkout)"]
    CC["Installed CLI"]
    CX["Evaluation harness"]
    LG["thin LangGraph node"]
  end
  CLI["Standalone callable with a versioned contract"]
  CC --> CLI
  CX --> CLI
  LG --> CLI

  subgraph Prep["Context preparation (separately callable)"]
    REFS["deterministic mandatory-reference resolution"]
    RANK["optional JEV ranking of PERMITTED evidence"]
    BUD["budget + gap report\n(denial is not absence)"]
    REFS --> RANK --> BUD
  end

  CLI -->|validated CapabilityInvocation| EXEC["CapabilityExecutor.ainvoke\n(reuse nodes_execute seam, NO scheduler)"]
  BUD -. "EnrichedContext (optional)" .-> EXEC
  CLI -. "prep-alone call" .-> Prep
  EXEC -->|on-demand, authorized| RETR["in-invocation retrieval\n(scope/permission/freshness/budget enforced)"]
  RETR -. evidence .-> EXEC
  EXEC <-->|role-scoped session| HOST["Claude Code CLI, Codex CLI or scripted specialist"]
  EXEC --> RESULT["one CapabilityResult\ncompleted/waiting/partial/blocked/failed\n+ usage, evidence, findings, provenance"]

  subgraph Authority["Kernel-owned, authoritative (reused, not re-created)"]
    REG["RegistrySnapshot + Admission (ADR-055)"]
    BPORT["BudgetPort (reserve-before-use)"]
    TRACE["tracer / artifacts / clock / cancel_probe"]
  end
  Authority -. read-only deps .-> EXEC
  Authority -. read-only deps .-> Prep

  EVAL["Eval harness: agent-alone / prep-alone / retrieval-alone / 4-arm compare\noffline fake provider; explicit live runs SEPARATE"]
  EVAL -. pinned cases .-> CLI
```

## Decision

### 1. A scheduler-free single-capability execution path

*(Amended 2026-12-21.)* The runner MUST execute exactly one capability per invocation, in the
same order the kernel seam uses: admit, run the provider under the assignment's time limit, then
return exactly one result. It MUST NOT require the decision scheduler's routing, split,
interaction, lifecycle, or integrate nodes, and MUST NOT import LangGraph run state. It MUST
reuse `CapabilityInvocation` and `CapabilityResult` from `kernel/contracts` as they stand, and it
MUST NOT define a second invocation or result type. It MUST NOT import kernel packages outside
the shipped boundary (`kernel/contracts`, `kernel/standalone_agent`). Its executor is its own
provider dispatch (`providers.run_provider`), not `CapabilityExecutor.ainvoke`.

### 2. One versioned contract, validated at every edge

The runner MUST validate the input payload against its declared schema, MUST return a result
that satisfies the `CapabilityResult` lifecycle invariants, and MUST validate the **actual
artifacts** a capability produces, not only the result envelope. Every invocation MUST carry
`capability_version`, `versions`, `input_fingerprint`, and `attempt`, and the
run record MUST link these to the result via `invocation_id`. The result MUST carry `usage` (with `cost_provenance` never silently `unavailable` when a cost is
known), timing, and evidence/finding provenance. Execution success MUST NOT be reported as an
answered question (per [ADR-064](ADR-064-persona-discovery-before-feature-planning.md); see
catalog EVAL-F, EVAL-I).

### 3. Isolated sessions, role permissions, safe retries, and explicit non-results

Each run MUST execute in an isolated session that cannot mutate shared run state. The runner
MUST enforce the invoked role's permissions (data read scope and tool scope) and MUST NOT
widen them. Retries after an interrupted write MUST be idempotent and MUST use `attempt`,
`input_fingerprint`, and `Continuation` (`resume_reason == "retry"`) so a partial prior write
is reconciled rather than re-applied. The five statuses MUST be used as typed and routed
distinctly: BLOCKED names a prerequisite. Only a FAILED result with explicit retry permission allows an automatic retry.
**Denial is not absence** — a denied, stale, budget-dropped, or out-of-scope reference MUST
be represented as a named, explicit disposition, never as an empty or absent result
(catalog EVAL-B, EVAL-E, EVAL-G, EVAL-H).

### 4. Context preparation as a separately callable capability *(planned)*

Context preparation MUST be invocable on its own, independent of any agent step. It MUST
deterministically resolve the mandatory references for a goal, MAY optionally rank the
**permitted** evidence with JEV, and MUST report the budget consumed and an explicit gap
list. Its result MUST distinguish `gathered` from `partial`/`unavailable`/`disabled`, and MUST
report `status: gathered` only when every mandatory reference resolved; any missing mandatory
reference MUST produce a naming `limitations` entry rather than a silent hole. Separate
on-demand retrieval MAY gather additional **authorized** context within the same invocation,
with or without a prior preparation step, and MUST enforce scope, permission, freshness, and
budget on every gathered item (catalog EVAL-B, EVAL-C, TEST-2, TEST-3).

### 5. Three invocation surfaces under one contract; offline and live kept apart

The installed CLI, evaluation harness and thin LangGraph node call the same library entry.
The CLI (`cli.py`) and the graph node (`graph_node.py`) both call `run_assignment`. The
evaluation harness is planned.
Each live adapter launches **one specialist via Claude Code CLI or Codex CLI** with the role
instructions and tools for that invocation. Hosting a skill alone does not satisfy this.
An offline scripted specialist must exercise the same input, tool-request and artifact
boundaries. `ScriptedJev` only fakes Jev assessments. Each live-provider run MUST be a separate, explicitly
labeled case and MUST NOT be substituted as proof for what the offline suite asserts. An
offline fake pass MUST NOT be reported as live-provider proof (catalog EVAL-F, TEST-1…5).

The [standalone CLI journey](../../product-truth/flows/leafcutter/standalone-agent-cli.flow.json) can ship first. The installed command validates a [role assignment](../../product-truth/schemas/standalone-cli-assignment.schema.json) and projects a terminal [receipt](../../product-truth/schemas/standalone-cli-result.schema.json) from the shared result. The [first offline proof](../../analysis/agent-execution-context-handoff.md) needs only one installed role, the scripted provider and supplied context. Graph parity and live provider checks have separate evidence.

### 6. Separately measurable evaluation with independent controls *(planned)*

The eval design MUST measure four things on the **same pinned cases** against a frozen
repository snapshot: the agent alone on curated inputs; preparation alone; interactive
retrieval alone; and the comparison of **curated / prepared / minimal+retrieval /
prepared+retrieval**. Each case MUST carry independent expected evidence computed outside the
capability under test, and MUST be scored against that evidence — never by inter-arm
consensus. Source-oracle inspection MUST NOT replace tool output during execution. Planned
cases MUST remain distinguishable from runnable tests and from recorded results (catalog §6,
EVAL-D, EVAL-J).

### 7. Packaging: the build, install, and update MUST ship the runner install-relative

The existing Leafcutter build/install/update MUST ship the runner, the agent/capability
definitions, the schemas, the required runtime dependencies, and each enabled mode's context assets to a
consumer with **install-relative paths**. The shipped set MUST be classified in
`config/package_boundary.json`, MUST be carried by a deploy phase added to `scripts/build.py`
(not interleaved into an existing phase), and MUST be covered by the intra-package closure
guard (`compute_intra_package_closure` / `_check_intra_package_closure_guard`) for every data
file the runner reads at runtime, not only its imports. Declare the runtime dependencies for the selected subset in the consumer package.
The explicit-input baseline must work without JEV, Neo4j or an active LangGraph service. Correctness MUST be proven from a **clean consumer** produced by
`build.py --target-dir`, exercised from outside the package source tree, with no developer
paths embedded and no credentials needed for the offline smoke; a pass sourced from the
package's own workspace venv MUST NOT be accepted as evidence (catalog EVAL-K…EVAL-N).

### 8. Authority, and no new external reach

*(Amended 2026-12-21.)* Inside the kernel, kernel-owned lifecycle, identity, permission, budget
(`BudgetPort`, reserve-before-use), and observability remain authoritative, and any capability
admitted to the kernel registry MUST carry a valid `Admission` per
[ADR-055](ADR-055-capability-registry-starts-empty.md). The standalone runner does not ship those
packages. It MUST therefore enforce its own admission and budget, and both MUST fail closed:
- Admission refuses an unknown or unsupported role, an invalid assignment, and a read outside
  the granted `read_roots`, before any provider starts (`errors.AdmissionError`).
- The budget charges every workspace read against `limits.reads` and blocks when exceeded
  (`ReadLedger`). The run also stops on `limits.seconds`, and the provider receives
  `limits.tokens`.

If the kernel's `Admission` or `BudgetPort` is later moved into the shipped boundary, the runner
SHOULD switch to it rather than keep a second copy. This decision MUST NOT grant any new
permission to contact an external service, send repository context, publish records, or
change existing access rights; existing authorization boundaries under
[ADR-053](ADR-053-intelligence-selection-deterministic-jev-llm-human.md) and
[ADR-054](ADR-054-process-representation-and-maturity-model.md) still apply, and legacy
workflows MUST remain usable.

### 9. Component preconditions, dependencies, authority, and permissions

| Component | Preconditions (MUST hold before it runs) | Parallelizable with | Authority / eval control | Data permission | Tool permission |
|---|---|---|---|---|---|
| Runner entry (contract surface) | Pinned `RegistrySnapshot`; validated `CapabilityInvocation`; isolated session | Independent runs are mutually parallel | One result per valid invocation, with CLI protocol failures identifiable separately | Only the invocation's declared inputs | CLI only; no peer calls |
| Single-capability executor | Bound executor resolvable; `ExecutionContext` built; budget reserved | Parallel for isolated workspaces or disjoint artifact targets | Five-state result invariants; cancel-probe checked before start | Role's declared read scope; known evidence via `evidence_lookup`, new reads through the authorized tool | Role's declared tools; no state mutation |
| Context preparation | Goal + workspace/repository root; mandatory-reference set defined | Before the executor when selected, independently callable for eval | `gathered` only if all mandatory refs resolve; budget + named gaps | Read-only, scoped, redacted excerpts | Deterministic local search; JEV only if ranking enabled |
| On-demand retrieval | Explicit authorization model; budget available | Within one invocation, after prep or minimal | Scope/permission/freshness/budget enforced; denial named, not absent | Only authorized sources | Registered bounded reads only |
| Eval harness | Pinned cases; frozen repo snapshot; independent expected evidence | Four arms over one case in one harness invocation | Scored vs independent golden; offline fake default; live separate | Fixture inputs only | Fake provider by default |
| Packaging / deploy phase | `package_boundary.json` classification; closure-guard coverage | Added phase runs beside existing phases without replacing them | Clean-consumer offline smoke from outside the source tree | Install-relative paths; no dev paths | `build.py --target-dir`; no credentials for smoke |

## Consequences

### Positive

- The portable, self-onboarding outcome becomes reachable for the kernel subsystem: a
  consumer can run one specialist with supplied context, under one versioned contract, on
  either host or a LangGraph node.
- Preparation, retrieval, and the agent become **independently measurable**, so a regression
  in one is not laundered through another's apparent success.
- Reusing the existing boundary and kernel-owned authority avoids a second invocation/result
  model and a second permission or budget mechanism.

### Negative

- Shipping a portable kernel subset plus its versioned dependencies widens the
  consumer install surface and its upgrade burden.
- A single-capability path that deliberately omits the scheduler must re-document which
  safety properties the scheduler used to provide (interaction, split) and which now simply
  do not apply to a one-capability run.
- The four-arm eval multiplies run cost per pinned case and requires an independently
  authored golden per case.

### Operational

- `scripts/run_kernel.py` is a dev-tree launcher today; a consumer-facing launcher equivalent
  must be deployed from `templates/` (the source-tree script is not a deploy source).
- Static analysis traversed the kernel when called directly, but today's deployment
  manifest omits it. Verify the proposed entry point in the deployed manifest and test
  missing assets with a real installed invocation to catch silent fallbacks.
- Read access is the intersection of the caller grant, role, repository and current
  invocation. Deny by default. Deduct each permitted read from the same finite budget.
  Freeze limits per case across comparable arms and reject a missing limit before scoring.
- `disabled` records a configuration choice. `unavailable` records an enabled source that
  cannot serve a request. `no_evidence` requires a successful search. A missing mandatory
  input blocks dependent work and identifies the needed reference.
- Prove offline execution after installation. Record any network requirements of dependency
  bootstrap separately. See the [installation and evaluation prerequisites](../../analysis/agent-execution-context-prerequisites.md).
- Only what the Status table lists under **Exists** is implemented. Links to this ADR from
  `CLAUDE.md`, `plan-feature`, and the decision-kernel component doc MUST NOT report the
  planned parts (§4, §6, retrieval, Codex) as implemented runtime behavior.

## Alternatives

- **Drive one specialist through the full decision scheduler/service (`run`).** Rejected. The
  scheduler's routing, split, interaction, and lifecycle machinery is unnecessary for a
  single pinned capability and couples the portable runner to LangGraph run state the
  consumer neither has nor needs — the brief explicitly asks for a path that does not require
  the full scheduler.
- **Move the built runner onto the `CapabilityExecutor.ainvoke` / `nodes_execute` seam (as §1
  first required).** Rejected 2026-12-21. The seam imports seven kernel packages outside the
  shipped boundary (see "Amendment 2026-12-21"), so every consumer install would grow to carry
  them. The contract types are shared, so the result shape cannot drift from the kernel's.
- **A second, runner-specific invocation/result type.** Rejected. It would let the portable
  contract drift from the kernel's enforced five-state lifecycle and permission/budget
  invariants, so a consumer result could satisfy the runner while violating the kernel
  contract the eval and sign-off paths rely on.
- **Keep the kernel dev-only and expose it through a hosted service instead of shipping it.**
  Rejected. It fails the stated installation need — a run in an unrelated repo with no source
  checkout and no credentials for an offline smoke — and would require granting new external
  reach this decision forbids in §8.
- **Fold context preparation into the agent invocation only (no separate call).** Rejected.
  It makes preparation unmeasurable on its own (the prep-alone and four-arm comparison in §6
  become impossible), so a preparation regression could only ever be observed indirectly
  through a downstream agent's output.
- **Ship the whole `kernel/` tree verbatim with its dev dependencies.** Rejected as the
  default. It drags dev/CI-only concerns (e.g. the Neo4j acceptance pin) into every consumer
  install; the portable subset and the consumer dependency set are themselves decisions that
  §7 requires to be made explicitly rather than by shipping everything.

## References

- [Consumer discovery catalog](../../analysis/agent-execution-context-consumers.md) — the
  ADR-064 discovery and planned evaluation cases this decision serves.
- [ADR-064 — Persona Discovery Before Feature Planning](ADR-064-persona-discovery-before-feature-planning.md)
- [ADR-062 — Standalone Knowledge Retrieval](ADR-062-standalone-knowledge-retrieval.md)
- [ADR-052 — Capabilities Replace Agents](ADR-052-capabilities-replace-agents-prompts-are-compiled.md),
  [ADR-055 — Capability Registry Starts Empty](ADR-055-capability-registry-starts-empty.md)
- [Decision kernel component](../components/decision-kernel.md),
  [How to run the decision kernel](../../how-to/run-the-decision-kernel.md)
