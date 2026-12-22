---
title: "Architecture Decision Records"
description: "Index of all Architecture Decision Records (ADRs) for the leafcutter-ai package, listing each decision's number, status, title, and date."
type: "reference"
created: '2026-08-13'
last_updated: '2026-12-21'
status: active
components:
- documentation_system
---

# Architecture Decision Records

This directory contains Architecture Decision Records (ADRs) for the leafcutter-ai
package. ADRs document significant architectural decisions — the context, the choice
made, and the consequences — so that future contributors can understand *why* things
are the way they are.

Every ADR owns exactly one integer. Regenerate this index after adding or
renumbering an ADR:

```bash
python scripts/adr_refs.py --index --write
```

## Index

| # | Status | Title | Date |
|---|--------|-------|------|
| [ADR-001](ADR-001-self-hosting-boundary.md) | Active | Self-Hosting Boundary — Config-Driven Path Resolution | 2026-08-13 |
| [ADR-002](ADR-002-dual-platform-compilation.md) | Active | Dual Platform Compilation for AI Agents | 2026-05-22 |
| [ADR-003](ADR-003-test-source-of-truth-discipline.md) | Accepted | Tests Are Mirrors of Production Contracts — Contract Shrinkage During Test Repair Requires Explicit Authorization | 2026-05-22 |
| [ADR-004](ADR-004-consolidated-output-root.md) | Active | Consolidated Output Root — All build.py Artifacts Under .leafcutter/ | 2026-05-27 |
| [ADR-005](ADR-005-frontend-coder-agent.md) | Active | frontend-coder as a First-Class Sibling Implementation Agent | 2026-05-28 |
| [ADR-006](ADR-006-flatten-supervisor-chain.md) | Accepted | Flatten the Supervisor Chain — ticket-supervisor at Depth 0 | 2026-05-29 |
| [ADR-007](ADR-007-contract-driven-acs.md) | Accepted | Contract-Driven Acceptance Criteria | 2026-06-04 |
| [ADR-008](ADR-008-ac-store-schema-id-format-enforcement.md) | Active | AC Store — YAML Schema, ID Format, and Bidirectional Enforcement Model | 2026-06-04 |
| [ADR-009](ADR-009-itpo-no-source-code-access.md) | Accepted | IT Product Owner v3 — Source Code Access Restriction | 2026-06-05 |
| [ADR-010](ADR-010-ac-store-as-authoritative-backlog.md) | Active | AC Store as Authoritative Backlog — Source-of-Truth Inversion | 2026-06-05 |
| [ADR-011](ADR-011-learning-emission-sink.md) | Active | Learning Emission Sink — Separate knowledge_emissions.jsonl vs Reuse | 2026-06-05 |
| [ADR-012](ADR-012-retire-create-ticket-js.md) | Accepted | Retire create-ticket.js — /plan-feature + /build-ac as Canonical Ticket-Creation Path | 2026-06-16 |
| [ADR-013](ADR-013-portable-skill-script-deployment-boundary.md) | Accepted | Portable Skill Script Deployment Boundary — Consumer-Facing vs Package-Internal | 2026-06-17 |
| [ADR-014](ADR-014-exception-guard-enforcement-scope.md) | Accepted | Exception-Handling Guard Enforcement Scope | 2026-06-17 |
| [ADR-015](ADR-015-guard-honors-noqa-ble001.md) | Active | Exception-Handling Guard Honors Inline `# noqa: BLE001` Suppression | 2026-06-18 |
| [ADR-016](ADR-016-ci-fresh-clone-test-dependencies.md) | Active | CI Fresh-Clone Test Dependencies — Build Step Required Before Test Suite | 2026-06-24 |
| [ADR-017](ADR-017-computed-quality-gates.md) | Active | Computed Quality Gates | 2026-07-01 |
| [ADR-018](ADR-018-agent-isolation-topology.md) | Active | Agent Isolation Topology — Per-Feature Clones + Hub Branch-Protection, Retire Shared-Worktree Drives | 2026-07-06 |
| [ADR-019](ADR-019-build-feature-inline-phase-dispatch.md) | Accepted | build-feature.js Inlines the Phase-Dispatch Loop | 2026-07-09 |
| [ADR-020](ADR-020-live-surface-tester.md) | Accepted | Live Surface Tester — Port Registry, Read-Only Constraint, and Conditional | 2026-06-03 |
| [ADR-021](ADR-021-plan-feature-product-truth-phase.md) | Accepted | Always-On Product-Truth Authoring Phase in /plan-feature | 2026-07-14 |
| [ADR-022](ADR-022-mockups-are-the-real-app-in-mock-mode.md) | Proposed | Mockups Are the Real Application in Mock Mode (Data-Layer Mock Provider or Throwaway Real-DB Seed) | 2026-07-15 |
| [ADR-023](ADR-023-product-truth-flow-first-upstream-layer.md) | Accepted | Product-Truth Store as the Flow-First Upstream Layer Beside the AC Store | 2026-07-14 |
| [ADR-024](ADR-024-interactive-pause-resume.md) | Active | Interactive Gates Pause and Persist Instead of Cancelling When Headless | 2026-07-20 |
| [ADR-025](ADR-025-first-class-flow-decisions.md) | Active | Decisions Are First-Class Flow Entities, Rendered as Chained Diamonds | 2026-08-10 |
| [ADR-026](ADR-026-ac-driven-build-v2-phased-migration.md) | Active | AC-Driven Build v2 — Phased, Dogfooded, Backward-Compatible Migration | 2026-08-12 |
| [ADR-027](ADR-027-tdd-workflow-enforcement.md) | Active | Test-First Workflow Enforcement in the Agentic Build Pipeline | 2026-05-27 |
| [ADR-028](ADR-028-test-fixture-convention.md) | Proposed | Test Fixture Convention: load_fixture() Helper and tests/fixtures/ Directory Layout | 2026-06-04 |
| [ADR-029](ADR-029-adr-number-collision-prevention.md) | Active | ADR Number Collision Prevention — Pre-Commit Guard Over the Integer Sequence | 2026-08-13 |
| [ADR-030](ADR-030-dual-engine-workflow-support.md) | Active | Dual-Engine Workflow Support — Canonical E2 Authoring + Build-Time E1 Shim | 2026-07-01 |
| [ADR-031](ADR-031-worktree-quality-gate-guard.md) | Active | Worktree Quality Gate Guard — Execution-Proof Fail-Closed Design | 2026-07-06 |
| [ADR-032](ADR-032-tiered-parallel-code-smell-review.md) | Active | Tiered Parallel Code-Smell Review (Modern-12 Bucket Split + Depth-1 Orchestration) | 2026-08-11 |
| [ADR-033](ADR-033-agent-model-tiers.md) | Active | Agent Model Tiers and Gatekeeper Escalation | 2026-08-13 |
| [ADR-034](ADR-034-knowledge-write-ownership.md) | Active | Knowledge Write Ownership — the Harvester Writes, Agents Only Emit | 2026-08-25 |
| [ADR-035](ADR-035-fast-lane-closed-producer-roster.md) | Active | The Fast Lane's Producer Roster Becomes Data, But Stays Closed | 2026-08-25 |
| [ADR-036](ADR-036-documentation-dispatch-caller-boundary.md) | Active | Documentation Dispatch Is Caller-Dependent — documentation-expert Is a Human Entry Point, Never an AC's assigned_agent | 2026-08-26 |
| [ADR-037](ADR-037-whole-collection-uniqueness-pass.md) | Active | Whole-Collection Uniqueness Pass — Verdict-Object Contract and Decision-Namespace Guard Registration | 2026-08-18 |
| [ADR-038](ADR-038-commit-guardian-shared-change-set-derivation.md) | Active | Commit Guardian Shared Change-Set Derivation | 2026-08-31 |
| [ADR-039](ADR-039-fast-lane-occupied-workspace-refusal.md) | Active | Fast-Lane Occupied-Workspace Refusal | 2026-09-07 |
| [ADR-040](ADR-040-knowledge-write-publication-rides-completion-commit.md) | Active | Knowledge-Write Publication Rides the Completion Path's Own Commit | 2026-09-07 |
| [ADR-041](ADR-041-recomputed-attribution-at-item-granularity.md) | Active | Ownership in an Installed Tree Is Decided by Recomputed Attribution at Item Granularity | 2026-09-08 |
| [ADR-042](ADR-042-product-truth-checker-outcome-vocabulary.md) | Active | The Product-Truth Checker Reports a Closed Outcome Vocabulary on a Structured Channel | 2026-09-09 |
| [ADR-043](ADR-043-journey-record-carries-its-own-behind-mark.md) | Active | A Journey Known to Be Behind Carries a Durable `behind` Mark in the Record Itself | 2026-09-09 |
| [ADR-044](ADR-044-example-content-self-declares-its-product.md) | Active | Example Content Declares Its Example Product in One `example_product` Key, Cross-Checked Against Its Product Root | 2026-09-16 |
| [ADR-045](ADR-045-observed-refusal-establishes-protection.md) | Active | A Check Counts as Protection Only Once It Has Been Observed Refusing | 2026-09-14 |
| [ADR-046](ADR-046-completion-demanded-set-is-record-only.md) | Active | The Completion Decision's Demanded-Step Set Is Derived Solely From the Ticket's Own Record | 2026-09-14 |
| [ADR-047](ADR-047-single-writer-ticket-close-path.md) | Active | The Finished State Is Written Only by the Mechanism That Checks It | 2026-09-21 |
| [ADR-048](ADR-048-order-independent-per-ticket-completion.md) | Active | One Run Gives One Answer Per Condition — Completion Is Order-Independent | 2026-09-22 |
| [ADR-049](ADR-049-record-checker-trigger-scope.md) | Active | The Record's Checker Triggers on a Scope Derived From Its Own Resolvable-Pointer Surface | 2026-09-25 |
| [ADR-050](ADR-050-runtime-reachability-guard-refuses-not-warns.md) | Active | The Runtime Reachability Guard Inventories the Built Surface and Refuses, Never Warns | 2026-09-25 |
| [ADR-051](ADR-051-developer-repo-guard-session-exclusivity.md) | Active | The Developer-Repo Guard Holds a Session-Exclusive Lock Instead of Narrowing Its Diff | 2026-09-28 |
| [ADR-052](ADR-052-capabilities-replace-agents-prompts-are-compiled.md) | Active | Capabilities Replace Agents — Prompts Are Compiled Outputs, Not the Source of Truth | 2026-09-30 |
| [ADR-053](ADR-053-intelligence-selection-deterministic-jev-llm-human.md) | Active | Intelligence Selection — Deterministic vs Jev vs LLM vs Human | 2026-09-30 |
| [ADR-054](ADR-054-process-representation-and-maturity-model.md) | Active | Process Representation and the Process-Maturity Model — Workflow vs Policy/Checklist vs LLM-Guided | 2026-09-30 |
| [ADR-055](ADR-055-capability-registry-starts-empty.md) | Active | The Kernel's Capability Registry Starts Empty — Legacy Agents and Skills Enter Only by Recorded Decision | 2026-09-30 |
| [ADR-056](ADR-056-colony-memory-evidence-reinforcement.md) | Active | Colony Memory — Evidence Reinforcement from Observed Outcomes | 2026-09-30 |
| [ADR-057](ADR-057-colony-memory-store-optional-postgres.md) | Active | Colony Memory Store — Optional PostgreSQL Behind a ColonyMemory Port | 2026-09-30 |
| [ADR-058](ADR-058-langfuse-colony-history-scores-datasets.md) | Active | Langfuse Is the Colony History — Every Node Traced, Decisions Scored, Datasets as Regression Memory | 2026-09-30 |
| [ADR-059](ADR-059-decision-store-reviewable-yaml-records-now-graph-later.md) | Active | Decision Store — Reviewable YAML Records Now, a Graph Later | 2026-10-01 |
| [ADR-060](ADR-060-source-of-truth-and-approval-authority.md) | Active | Source of Truth and Approval Authority — Git Is Canonical, a Human Approves, Precedent Is Evidence | 2026-10-01 |
| [ADR-061](ADR-061-identity-of-declared-and-learned-records.md) | Active | Identity — Existing Ids Stay, Decisions Get a Kernel-Minted Id, Records Are Keyed by Repository, Kind and Id | 2026-10-01 |
| [ADR-062](ADR-062-standalone-knowledge-retrieval.md) | Active | Standalone Knowledge Retrieval over Immutable Git Projections | 2026-10-01 |
| [ADR-064](ADR-064-persona-discovery-before-feature-planning.md) | Active | Persona Discovery Before Feature Planning | 2026-10-01 |
| [ADR-065](ADR-065-colony-learned-statistics-neo4j-aggregates.md) | Active | Colony Learned Statistics Live in Neo4j as Derived Aggregates — Supersedes ADR-057 in Part | 2026-10-02 |
| [ADR-066](ADR-066-kernel-resolves-named-terms-and-finds-its-own-root.md) | Active | The Kernel Resolves Named Terms by Research and Finds Its Own Repository Root | 2026-10-02 |
| [ADR-067](ADR-067-kernel-splits-bundled-requests-into-approved-parts.md) | Active | The Kernel Splits a Bundled Request into Parts a Person Approves | 2026-10-05 |
| [ADR-068](ADR-068-drift-exempt-gets-its-own-result-column.md) | Active | A Drift-Exempt Recorded Output Gets Its Own RESULT Column | 2026-10-09 |
| [ADR-069](ADR-069-durable-log-root-for-workspaces.md) | Active | One Durable Log Root for Every Workspace, Declared as a Build Input | 2026-10-09 |
| [ADR-070](ADR-070-shell-runner-runs-workflow-shell-commands.md) | Active | One Narrow shell-runner Runs Workflow Shell Commands, and a Reply That Is Not a Result Ends the Run | 2026-10-12 |
| [ADR-071](ADR-071-test-intent-is-not-a-test-contract.md) | Active | Test Intent Is Not a Test Contract | 2026-10-14 |
| [ADR-072](ADR-072-code-aware-test-designer-may-read-source.md) | Active | The Code-Aware Test Designer May Read Source | 2026-10-14 |
| [ADR-075](ADR-075-requirement-rule-check.md) | Active | Mechanical Requirement Rules Are Checked by One Fail-Closed Rule Check | 2026-10-21 |
| [ADR-076](ADR-076-verification-methods-for-non-test-requirements.md) | Active | Requirements That Need No Test Are Proven Done by a Typed Verification Method | 2026-10-25 |
| [ADR-078](ADR-078-plan-feature-pause-resume-runtime.md) | Active | Which Runtime /plan-feature's Pause, Resume and Human Gates Run On | 2026-10-25 |
| [ADR-081](ADR-081-wrong-version-pins-replay-replacements-per-work.md) | Active | Wrong-Version Pins Replay Replacements, per Piece of Work, in the Workspace | 2026-10-25 |
| [ADR-082](ADR-082-declared-replacement-wins-over-pin-and-preparer.md) | Active | A Declared Replacement Wins over a Pin and over the Preparer | 2026-10-30 |
| [ADR-083](ADR-083-standalone-agent-execution-and-context.md) | Active | Standalone Agent Execution and Separable Context | 2026-12-20 |
| [ADR-084](ADR-084-langgraph-is-the-orchestration-runtime.md) | Active | LangGraph Is Leafcutter's Orchestration Runtime; Host CLIs Do the LLM Work | 2026-12-21 |
| [ADR-085](ADR-085-atlas-controls-runs.md) | Active | Atlas Is Where a Person Starts, Follows and Answers Leafcutter Runs | 2026-12-21 |
| [ADR-086](ADR-086-moving-every-route-onto-langgraph.md) | Active | Moving Every Route onto LangGraph — Order, Parity, Retirement and Paused Runs | 2026-12-21 |
| [ADR-087](ADR-087-jev-first-host-fallback-template.md) | Draft | One Reusable Jev-First, Host-If-Unsure Template for Every Jev Node | 2026-12-21 |
