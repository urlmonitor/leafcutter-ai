---
title: "Generate standalone CLI roles from the agent templates"
description: "Proposed common CLI acceptance criterion, first role groups and tests for a relocated consumer."
type: explanation
status: draft
created: '2026-12-20'
last_updated: '2026-12-21'
components: [decision_kernel, build_pipeline, ac_driven_dev, testing_quality]
---

# One CLI contract for all current Leafcutter roles

## Proposed shared AC under DK-700a

**Given** a fresh, relocated consumer install and its registry of active roles, **when** a permitted caller runs `leafcutter agent run <role-id>` with the role's valid assignment, scoped evidence, explicit provider and output location, **then** the CLI uses that role's installed instructions, runs the role and returns a validated result in its declared format, with execution evidence. Invalid assignments, missing authority, unavailable providers and unknown roles produce distinct failures and no unauthorized writes. Caller, tool and approval restrictions survive the move to the CLI.

The catalog test enumerates every active ID. The first migration preserves existing Claude behavior for the selected roles before they are connected through LangGraph. Verify installed prompts, inputs, outputs, handoffs and refusals for those roles. Keep all existing tests and CI gates. Show untested roles and missing evaluations separately. They do not block moving the selected roles. No new live runs, comprehensive benchmarks or semantic grader are required for migration. A catalog entry alone does not establish that a role runs, and scripted evidence cannot establish model quality.

## First delivery

Keep two independently selectable groups under the shared outcome. Group membership controls coverage, not execution order. Count the existing BA once. Supply upstream results as fixtures, then evaluate the real handoffs separately.

| Planning role | Approved input | Independently checked result |
|---|---|---|
| ac-triage | Request and AC inventory | Route, matching IDs and appropriate existing parent |
| pt-classifier | Request and current Product Truth inventory | Applicable data, mockup and flow stages with reasons |
| mock-data-author | Source facts, entity definitions and invariants | Proposed dataset with valid references and consistent examples |
| mockup-author | Story, state and approved data | Proposed screens linked to the right records and actions |
| flow-author | Source contracts, approved data and applicable screens | Steps, branches, inputs, outputs and acceptance scenarios |
| product-owner (BPO) | Request, scope and applicable product evidence | L0 and L1 outcomes or links to an existing parent |
| business-analyst | Approved L1 and scoped product evidence | Draft L2 and L3 ACs covering the requested steps and branches |
| it-po | Authorized handoff with the approved BA records and technical constraints | Enrichment that preserves product intent and checks reciprocal handoffs |
| test-designer | Authorized handoff with requirements and test intent | Test designs covering required clauses, with the original requirements preserved |

The build pair is separately testable in the same plan.

| Role | Supplied evidence | Result | Reject or stop |
|---|---|---|---|
| test-writer | Scoped AC, test design when required, source snapshot and permitted test paths | Proposed test patch with target assertions, links to the AC and red evidence if executed | Missing required design, changes to production code, a fabricated failing test run |
| python-coder | Scoped AC, independent test baseline, pinned source snapshot, allowed production paths | Proposed production patch, links to the AC and verification evidence if executed | Missing prerequisites, editing the test to force a pass, claims of unobserved execution |

Use the installed instructions and existing Fast Lane constraints. Respect workflow-only caller restrictions. A saved test fixture must be sufficient to run the coder alone. A test writer must work without running the coder. Both bindings must reject cross-role output and paths outside their grants. A standalone proposal confers no authority to commit, approve, merge, or run arbitrary commands. Missing execution evidence must stay visible.


A future planning graph should choose stages according to the route, run deterministic validators and own approval, handback and persistence. A successful role call returns a proposal. It cannot grant itself publication rights. Preserve the existing restrictions for infrastructure helpers such as commit, worktree setup and shell execution.

## Prompt ownership and evidence

Keep `templates/agents/<role>.md` as the editable source. The build compiles and installs instructions. The binding selects the installed definition, approved input and output contracts, provider protocol and necessary tools. Reuse existing instructions for domain decisions. Separate host-specific actions like direct file writes and invoking another agent from the role's job. Never grant a tool just because the template mentions it.

At 97cceb411, all 61 active roles have installed definitions. The scripted implementation admits the BA only. The local adapter b56395a3d reads the installed BA instructions, obtains behaviors through a tool-free Claude call, then builds proposed AC files in Python. Its recorded run covers one example. The other roles have no demonstrated standalone execution in that baseline.

## Generate the CLI during the existing build

Use the Agents phase of `scripts/build.py`. Read the canonical template once with `template_compiler.parse_frontmatter` before the platform header filter. Compile the installed prompt with the current configuration, registry, skills and project substitutions. Emit a versioned machine-readable role catalog beside the runtime. Use installation-relative prompt and contract references. Resolve them after relocation. The catalog is generated, never hand-edited. A single launcher discovers the entries. Existing Claude, Gemini and agent-card generation must remain compatible.

| Existing source | Use in the CLI build |
|---|---|
| `name`, `description`, `model`, `produces` | Identity, help and declared result family. Check the registry ID and output family. |
| `inputs`, `pre_flight_reads` | Named parameters, requiredness and evidence the caller must supply or allow. Interpret conditions for the chosen mode. |
| `outputs`, `mutates` | Declared results and affected surfaces. Return proposed changes inside the caller’s allowed scope. |
| `tools`, `skills`, `spawn_allowlist`, `visibility`, `signoff`, `requires_verification` | Enforce the intersection of role limits, host capabilities and verified caller grants. Missing or descriptive fields cannot authorize access. |
| `behavioral_patterns` | Candidate behavioral tests. Keep example answers away from the authoring input. |
| `config/agent_registry.json` | Active inventory, template path, deprecation, category and caller metadata. Validate agreement with the source template. |

### Close the gaps in the same source

In the December 20 snapshot, 28 of 61 active templates have an empty `inputs` list. All 61 have the five self-description fields, but a present list is not proof of a complete invocation contract. For example, the BA, PO and IT PO declare a required `ticket_path` although planning can precede tickets. The test designer consumes a pre-pass report. The classifier returns a classification and the flow author returns a flow despite both declaring `produces: analysis`. Preserve these differences.

Extend the existing frontmatter where needed with typed, mode-specific schema references, caller restrictions and preconditions. For example, distinguish a supplied L1 and Product Truth for BA planning from a ticket-driven task. Preserve the existing ticket route. Do not infer executable validators from prose or duplicate prompt bodies in a CLI registry. Use a small shared adapter for each distinct transport or output shape only when the generic runner cannot validate and render it safely.

### Verification before calling a role runnable

1. Keep the existing self-description, agent-card, grant and compiled-prompt delivery checks. Validate names, duplicate IDs, template paths, schema references, declarations and caller policy at build time.
2. Build in an unrelated consumer with spaces in its path. Move it away from the source. Compare the installed catalog with every nonlegacy registry ID and load each referenced compiled prompt. Check manifest hashes, rebuild after a template change, retire stale entries, and respect dry-run and overwrite behavior.
3. For each selected role, exercise one valid fixture and one denied action through the installed CLI. Check the actual result contract, caller restrictions, denied writes and absence of fabricated tool evidence. Reuse existing fixtures and run offline. Authorize and label real provider evaluations separately.
4. A descriptor alone cannot mark a role ready. Fail the selected check on a broken contract or authority violation. Keep gaps for other roles visible without blocking this migration. Verify the selector returns only the intended group and its genuine prerequisites.
5. The planning graph can later route results between these roles, including the BA lint and correction step. Preserve single-role execution even when no graph is installed.

### Planning references

- [Current prerequisites](agent-execution-context-prerequisites.md)
- [Standalone runner](../product-truth/flows/leafcutter/standalone-agent-execution.flow.json)
- [Build roles](../product-truth/flows/leafcutter/standalone-build-pair.flow.json)
- [ADR-083](../architecture/adrs/ADR-083-standalone-agent-execution-and-context.md)


### Resolve a model tier for the selected provider

Author one neutral preference in the template. For example, the business analyst can declare `model_tier: smart`. Use `fast`, `standard` and `smart` as the initial proposed vocabulary. The active role list currently uses 7 Haiku, 44 Sonnet and 10 Opus aliases. Preserve existing choices during migration.

| Template preference | Claude alias in the current policy | Codex resolution |
|---|---|---|
| fast | haiku | Codex policy model and low reasoning effort |
| standard | sonnet | Codex policy model and medium reasoning effort |
| smart | opus | Codex policy model and high reasoning effort |

Treat this as a provider selection policy. Do not claim equal accuracy, cost or availability. Reuse the versioned policy in `config/codex_agent_compatibility.v1.json` and the existing [AGC-100b-2](../acceptance-criteria/agent-compatibility/AGC-100-native-codex-compatibility/AGC-100b-2.yaml) contract. The first adapter can use the Claude alias as a compatibility key for v1. Keep neutral tiers as the public interface, with per-provider resolution in one versioned lookup. Prefer installation settings over compiled provider-specific literals in templates. Never derive the tier from registry `tier`, which describes the agent hierarchy.

During migration, accept legacy template `model` aliases and convert them to the same neutral tier. Reject a conflicting dual declaration, unknown tier, missing mapping or unsupported provider with an actionable diagnostic. A provider explicitly marked unavailable must not silently fall back to another provider. Preserve deliberate parent inheritance only when the policy explicitly allows it and the invocation has an actual parent. Validate the existing Codex policy with its schema and check actual configured model availability separately before making a paid call.

Have `build.py` compile native prompt frontmatter and CLI metadata from the same resolver. The deployed CLI must forward the resolved model and supported reasoning setting through its selected host. Record requested tier, requested provider/model and observed model separately. Keep unknown observed values unknown. Scripted runs skip model dispatch. A test double should capture actual host arguments for both providers, including unknown and denied cases. Keep live eval opt-in.

**Migration checks.** The current registry and template aliases disagree for `brainstorm-lead` and `worktree-agent`. Preserve the existing compiled template choices for the migration preview. Reconcile or derive the redundant registry values before shipping. The local BA host strips prompt frontmatter and currently supplies no explicit model argument. A generated catalog alone does not enforce provider selection.


### Find and validate an agent's evaluations

This is follow-up work. Neither suite centralization nor the offline BA suite is required to move current behavior into LangGraph. Preserve the current evaluation sets and gates during migration.

Use the [shared eval registry](../../scripts/evals/agent_eval_config.json) and [existing runner](../../scripts/evals/README.md) for [TQ-200](../acceptance-criteria/testing-quality/TQ-200-per-agent-eval-coverage/TQ-200.yaml). The registry currently has 12 configurations for 10 distinct JSONL sets and nine current templates. The test designer has two sets and there are two comparison configurations. Neither a change to the BA template nor a change to [its standalone cases](../../eval/standalone-agent/cases.json) currently selects an evaluation through `eval_selector.py`.

Give each role one logical suite. The canonical template references its stable ID. A suite can group multiple sets, scoring modes and comparison variants. The build validates these references and derives the lookup from templates. Changing the template or a referenced case should select the affected runs and invalidate stale results. A missing suite is a visible coverage gap. A declared but broken reference fails validation. Keep the approved model policy and effective rights in force during evaluations.

| Record | Shared fields |
| --- | --- |
| Suite | Stable ID, revision, set references, scorer and threshold for each set |
| Case | Stable ID, golden or held-out split, input or fixture, allowed scope, expected outcome and role-specific checks, optional AC links |
| Run | Suite and case revision, prompt identity, provider and model when observed, evidence source, verdict, findings and evidence references |

A denied operation can be tested in either split. Include both permitted and denied behavior. Keep the [expected evidence](../../eval/standalone-agent/README.md) and scoring instructions outside the agent's inputs, tools and search roots. Install only safe role metadata in consumers. Treat missing evidence or an unclassified legacy case as a gap. Preserve historical comparisons and reuse the configured input field for legacy rows. Of 50 rows, 24 already validate against the [artifact row schema](../product-truth/schemas/agent-eval.schema.json). All 18 classifier rows pass [their own schema](../product-truth/schemas/classifier-eval.schema.json). Use mode-specific validation and normalize at the boundary.

Start by discovering and validating the BA suite offline, using EVAL-A and a denied case. Keep the semantic grader in the isolated BA evaluation effort. Scripted runs can verify packaging and denial behavior. They cannot establish live model quality. Keep this slice independent of the graph, other agents and migration of all legacy cases.

