---
title: "Prerequisites for standalone agent execution and context"
description: "Build order, consumer checks and comparison controls for the specialist runner."
type: explanation
status: draft
created: '2026-12-20'
last_updated: '2026-12-20'
components: [decision_kernel, build_pipeline, ac_driven_dev, testing_quality]
---

# What must work before each experiment

This is a planning checklist against source `faf3050ca`. It records the prerequisites for drafting and reviewing ACs. It makes no claim that an experiment has run.

## Inputs to the planning stages

| Stage | Required before drafting | Check before handing off |
|---|---|---|
| Architecture | [Attributed consumer needs](agent-execution-context-consumers.md), existing kernel contracts and the current package boundary | [Proposed ADR-083](../architecture/adrs/ADR-083-standalone-agent-execution-and-context.md) distinguishes the host adapters, context tools, evaluation inputs and install obligations. Mark unresolved decisions and implementation gaps explicitly. |
| Product Truth | Declared component, authoritative fields, realistic records with stable IDs, example input and expected output, actor and prerequisite per operation | The process uses the same identities across examples. A failure branch names a cause and permitted next action. Check every handoff and scenario, regenerate the index and run the store validator. Record human review separately. |
| Product owner | Consumer needs, reviewed source material, duplicate and standing-rule check | Write draft L0 and L1 outcomes in the canonical AC store. Assign the installer outcome an explicit parent. Trace each in-scope use to an owner. |
| Business analyst | Reviewed L0 and L1, component ancestry, relevant rules and patterns, process steps, branches and linked data | Cover success and failure with L2/L3 YAML, parent links, exact flow node references and observable outcome clauses for test design. Check both directions after generation. Flag absent input instead of guessing. |
| IT product owner | Reviewed behavior, artifact exchange, owner and system constraints | Record real prerequisites, roles, complexity, planned files, technical limits and exactly one test intent per outcome clause. Keep implementation details out of user outcomes. |
| Test designer | Stable clauses, accessible code, comparable tests and declared files | Open the relevant files. Record file findings, provenance and a code-aware test specification tracing each assertion to its clause. Hold unresolved requirements out of the approval batch. |

Keep proposed work separate from implemented or approved work. A pair of valid JSON files does not establish that the consuming agent can use them. A present file is insufficient if it has the wrong identity, version, workspace or authority.

## Materials for the product owner and BA

Use the [consumer catalog](agent-execution-context-consumers.md) and the [process flow](../product-truth/flows/leafcutter/standalone-agent-execution.flow.json), including every expanded step and branch. Use the reviewed parent feature records created in this planning run. The plant shop is test data only. Keep its UXP identities out of the actual Leafcutter requirement hierarchy.

Read the proposed [BA assignment](../product-truth/schemas/standalone-ba-input.schema.json) and [batch manifest](../product-truth/schemas/standalone-ba-output.schema.json) as payload schemas inside the kernel contract. The generic wrapper selects these by role and version. Check the actual files against the AC store schema separately. These schemas describe a design awaiting implementation.

Use the [case manifest](../../eval/standalone-agent/cases.json) to locate the [consumer assignment](../../eval/standalone-agent/consumer/assignment.json) and the [independent expected results](../../eval/standalone-agent/README.md). During evaluation, disclose only the consumer folder and the authorized role to the specialist. Never provide this review document, expected results or evaluator metadata as agent input.

For each planned requirement report the source flow ID and step or branch ID, parent, required artifacts, relevant test cases, behavior on failure and the producer of any upstream dependency. Distinguish the role authoring an AC from the specialist implementing it. Flag unmapped scenarios or unresolved role prerequisites before handing off.

## Smallest installed experiment

The [CLI journey and its checks](agent-execution-context-handoff.md) form a separate starting point. For the offline experiment, use the installed command with the scripted provider and an explicit assignment. A live adapter, a second role, LangGraph parity, prepared context, in-session retrieval, upgrades and comparative scoring are separate work. An `expects_from.ac_id` is a build prerequisite in the ticket conversion. Keep optional inputs out of that list on the direct path.

## Build order

Only the items in the middle column block the row. Rows sharing a prerequisite can proceed independently. Preserve required parent edges. For an extra execution dependency, put the producer ID in the consuming AC’s `depends_on` only when the deliverable is needed. Use `expects_from` and `delivers_to` for the exchanged artifact. A common topic alone creates no dependency.

| Deliverable | Requires | Evidence for the handoff |
|---|---|---|
| Versioned invocation and result | One explicit assignment, an agent definition and the permitted workspace | A fixture round-trips through the [kernel contracts](../../kernel/contracts/work.py). An unknown schema fails before a provider starts. Identify which existing fields are used and document any extension. |
| Minimal runner | Invocation and result contract | A fake provider completes from supplied context alone. Missing required input, CLI launch failure, malformed output and interrupted writes are distinguishable. Only validated artifacts inside the permitted scope are accepted. |
| CLI adapters | Invocation contract and fake-provider conformance fixtures | Claude and Codex each pass the same contract with separate sessions and explicit capability checks. The absence of one CLI does not disable the other. Offline fixtures never trigger a live call. |
| Context retrieval | Authorized workspace and versioned request, evidence and gap contracts | One permitted read returns its origin and version. Denied, stale, absent, conflicting and truncated results remain distinct. A denied read never becomes a claim that the fact is absent. |
| Optional preparation | Context contracts and a reader, initially a fixture | Resolve required artifacts by identity first. Missing mandatory inputs are reported. Optional JEV ranking cannot remove a required input. Record unresolved needs if the index or model is unavailable. Evaluate this step without an agent. |
| Additional reads during execution | Runner and retrieval contracts | The same authorized session requests evidence, receives only the allowed material and continues with preparation either on or off. A budget stops repeated requests. Changing the workspace or agent invalidates the session. |
| LangGraph node | Minimal runner | On identical recorded input, direct invocation and a one-node graph agree on the validated output. Resume after an artifact write cannot reapply that write. The simple CLI has no dependency on a running scheduler. |
| Installed baseline | Minimal runner and a deployable agent definition | The existing package build deploys the entry point, runtime imports, schemas and role instructions. A consumer invokes the offline case before optional context capabilities exist. |
| Installed context modes | Installed baseline plus each advertised mode | Each enabled mode ships its own readers, templates, policies, configuration and schemas. An unavailable optional backend leaves explicit-only execution functional. |
| BA comparison | Ground truth, baseline and the mode under test | The same case and oracle run under each supported provider. Score artifact correctness separately from retrieval coverage and provider availability. |

## What the current build includes

At `faf3050ca`, `scripts/build.py::_get_source_deployable_scripts` returned 448 paths and zero containing `kernel`. A separate read-only probe called [compute_intra_package_closure](../../scripts/build_referential_integrity.py) with the checkout root and each absolute source path.

| Entry examined | Resolved paths | Under kernel/ | Under kernel/scheduler/ |
|---|---:|---:|---:|
| scripts/run_kernel.py | 249 | 181 | 17 |
| kernel/capabilities/base.py | 68 | 33 | 0 |
| kernel/scheduler/nodes_execute.py | 74 | 39 | 2 |
| kernel/context_enrichment.py | 73 | 37 | 0 |

These are static dependencies of existing files. The final deployed set depends on the new entry point. Start from the executor interface and supply its runtime dependencies explicitly. The analyzer can traverse the kernel when given a root, but it reported unresolved dynamic data reads, including in `kernel/adapters/claude_code/install.py`. Classify each such read as a packaged asset or a consumer input. Add the actual entry point to the build manifest, verify dependencies from the deployed tree and exercise missing assets at runtime.

## Consumer installation test

1. Build with the standard [build entry point](../../scripts/build.py) into a fresh unrelated project with an existing user file. Use a target path containing spaces. Record the deployment manifest, interpreter dependencies and documented launch command.
2. Run from a directory outside the package source. Hide the source checkout, remove developer import paths and credentials, and use only the installed files and consumer configuration. A test that imports the producer checkout fails even when the answer looks right.
3. Run an offline provider against a local assignment, read its structured result and validate its proposed artifact. Resolve project data relative to the consumer and runtime assets relative to the install. Place conflicting sentinel records in the producer and consumer to detect wrong-root reads.
4. Repeat after moving the consumer and after a supported update. Preserve user-owned ACs, Product Truth, settings and unrelated files. Re-run a legacy Leafcutter smoke case. Remove one required packaged schema in a disposable copy and require a named missing-dependency diagnostic. A silent fallback to the developer checkout fails.
5. Separately exercise each authorized live CLI. Missing provider credentials produce a diagnostic for that provider. Keep offline checks and live evidence distinct.

Trace through [agent deployment](../../scripts/build_phases_agents_skills.py), [support script deployment](../../scripts/build_phases_script_deploy.py), [AC rule dependencies](../../scripts/build_phases_ac_store_rc.py) and the [build closure check](../../scripts/build_closure_guard.py). Verify the complete import and data dependencies. Copying a launcher that still imports an undeployed kernel fails this test.

## Controlled BA comparison

Use the [plant detail branch](../product-truth/flows/fern-and-fig/customer-buys-a-plant.flow.json) and [catalog](../product-truth/mock-data/fern-and-fig/catalog.mock.json) in an isolated consumer fixture. At the pinned revision the sample has example children but no UXP-210 parent file. Supply these fixture-only parents in the isolated store before invoking the BA.

- L0 goal `UXP-920` *Help shoppers choose a plant that can be delivered.*
- L1 outcome `UXP-920a` *A shopper viewing a plant can see what to do next for its current availability.* Link this record to the L0 and the `detail` and `notify` nodes. Include the consumer component hierarchy and standing rules.
- Use `snake-plant` with stock 0 and `monstera-deliciosa` with stock 12. Validate that the flow and catalog agree before starting. An absent parent is a separate blocked-input case with zero provider calls when known at admission.

The [runner flow](../product-truth/flows/leafcutter/standalone-agent-execution.flow.json) illustrates the proposed `ba.decompose-l1` binding. The inputs select a parent, flow, nodes and catalog. The [synthetic cases](../product-truth/mock-data/leafcutter/standalone-agent-runner.mock.json) summarize runs for review. In the runtime contract, the invocation identifies its input schema in `input_payload_schema`. Result usage is a list of provider records. A blocked prerequisite appears in an error or limitations. The wrapper must verify each file in the proposed batch using [the AC store schema](../../config/ac_store_schema.json) and the existing rules. Publish one file per AC only after the whole batch passes. Six cases have concrete fixture inputs and independent expectations. The test designer still needs to connect them to the new runtime and record the results.

For scoring, use the [in-stock control](../acceptance-criteria/ux-prototyping/UXP-210-buy-a-plant/UXP-210b.yaml) and [out-of-stock branch](../acceptance-criteria/ux-prototyping/UXP-210-buy-a-plant/UXP-210b-2.yaml) as behavioral references. Score the actual output against the current schema and parent conventions, independently of historical IDs. Withhold the target answer and generated reverse links from agent-visible inputs. Keep the expected behavior in a separate oracle. The out-of-stock case must replace Add to cart with Notify me. An in-stock control must still allow add-to-cart. A duplicate-requirement case deliberately restores the existing branch AC.

| Run | Start material | Additional reads |
|---|---|---|
| A | Curated required artifacts | Off |
| B | Prepared from the same authoritative artifacts | Off |
| C | Assignment and authorized references | On |
| D | Prepared from the same authoritative artifacts | On |

Pin corpus, prompt, role policy, provider, model and limits within each comparison. Start each run with a fresh session. Record required references delivered, irrelevant material, missing evidence, unsupported additions, branch coverage, schema and backlink validity, time, usage and retrieval count. An empty or forbidden result cannot score as complete. Compare JEV on and off separately. A measured provider failure remains visible.

Related requirements include [role-specific context](../acceptance-criteria/ac-driven-dev/ACD-1700-role-scoped-context/ACD-1700.yaml), [specialist compatibility](../acceptance-criteria/agent-compatibility/AGC-100-native-codex-compatibility/AGC-100.yaml) and [deployment completeness](../acceptance-criteria/build_pipeline/BP-900-deployment-completeness/BP-900.yaml). These establish scope. They do not prove the new runner is installed.

