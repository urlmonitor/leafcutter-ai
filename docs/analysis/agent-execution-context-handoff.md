---
title: "Business analyst handoff for standalone specialist execution"
description: "Scenario index for the reviewed process drafts and their independently testable components."
type: explanation
status: draft
created: '2026-12-20'
last_updated: '2026-12-20'
components: [decision_kernel, build_pipeline]
---

# Standalone specialist execution

Use the L0 and L1 records from this planning run as parents. The UXP-920 example is a synthetic customer project, never a parent for these requirements. Scope the ACs to a portable generic specialist runner. The BA is the first evaluation role. Defer the full scheduler and workflow migration.

Read [the decision](../architecture/adrs/ADR-083-standalone-agent-execution-and-context.md), [prerequisites and dependency order](agent-execution-context-prerequisites.md), [consumer discovery](agent-execution-context-consumers.md), [synthetic data](../product-truth/mock-data/leafcutter/standalone-agent-runner.mock.json) and [fixture guide](../../eval/standalone-agent/README.md). See the [case manifest](../../eval/standalone-agent/cases.json) for the frozen inputs. The cases describe expected behavior. No live execution is implied.

## First delivery – one installed CLI run

Start at the independent [CLI journey](../product-truth/flows/leafcutter/standalone-agent-cli.flow.json). Select [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) for the command or [DK-700e-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-2.yaml) for the installed offline proof, following required dependencies and excluding structural parent links. The [proposed CLI backlinks](standalone-agent-cli-backlinks.json) describe coverage. They do not make every linked scenario a prerequisite.

Proposed invocation from the root of a fresh installed consumer with the [assignment](../../eval/standalone-agent/consumer/assignment.json) and its referenced files:

```sh
leafcutter agent run business-analyst --provider scripted --input assignment.json --output ./results
```

Validate the [assignment envelope](../product-truth/schemas/standalone-cli-assignment.schema.json). Keep role, goal, limits and policy at the runner boundary. Resolve only the permitted sources for the [BA payload](../product-truth/schemas/standalone-ba-input.schema.json). No other agent, graph service, context preparation, retrieval, JEV or model credentials are required.

For the scripted check, start with an empty output directory. Expect exit 0 and exactly one [JSON receipt](../product-truth/schemas/standalone-cli-result.schema.json) on stdout. Diagnostics go to stderr.

```json
{"status":"completed","provider":"scripted","files":["UXP-920a-1.yaml","UXP-920a-1-i.yaml"],"error":null}
```

Compare both proposed files under `./results` with the [independent baseline](../../eval/standalone-agent/expected/baseline.json). Check the parent and flow links and the zero-stock alternative. Fail for a missing or extra proposal, a changed canonical store, or any access to expected answers. On failure publish no files, return an empty `files` array and name the cause. Run the same command with `--provider claude` or `--provider codex` only for a separately authorized live check. Record provider evidence separately.

| Scenario | Check | Draft coverage |
|---|---|---|
| `install-cli` | Install the command and verify it in a clean consumer | [DK-700e-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-1.yaml), [DK-700e-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-2.yaml) |
| `accept-assignment` | Validate the outer assignment and select the role payload | [DK-700a-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1.yaml), [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) |
| `run-specialist` | Use the supplied context with the scripted provider | [DK-700a-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2.yaml), [DK-700a-2-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-i.yaml), [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) |
| `emit-result` | Validate the proposal batch before writing a receipt | [DK-700a-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-3.yaml), [DK-700a-4](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-4.yaml), [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) |
| `invalidInput` | Reject invalid input before starting a host, exit 2 | [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml), [DK-700a-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1-i.yaml), [DK-700a-2-iii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-iii.yaml) |
| `providerFailed` | Report the unavailable or failed provider, exit 3 | [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml), [DK-700a-2-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-ii.yaml) |
| `invalidOutput` | Reject the entire batch for invalid content or an unsafe path, exit 4 | [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml), [DK-700a-3-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-3-i.yaml), [DK-700a-4-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-4-i.yaml) |
| `liveProvider` | Separate opt-in check with one authorized host | [DK-700a-2-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-ii.yaml), [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) |

### Preview the offline build scope

From this planning checkout in PowerShell, use the project Python environment. The draft tree is self-contained. The selector follows the chosen target's children and required dependencies. Keep the parent exclusion flag so the selector does not expand all sibling outcomes.

```powershell
$store = "docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution"
$ids = python .leafcutter/scripts/build_orchestration/fast_lane.py select_connected --ac DK-700e-2 --ac-root $store --exclude-structural-parent | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $ids) { throw "No build scope resolved" }
python .leafcutter/scripts/ac_store/goal_to_epic.py --store-root $store --ids ($ids -join ",") --dry-run
```

With this draft the command target `DK-700f-2` selects seven records. The installed proof `DK-700e-2` adds the clean-consumer check and its missing-asset case, for nine records total. The dry run previews ticket order only. It does not create tickets, run the proposed CLI or establish that a default build workflow will use this selector. Review the selected IDs and any `expects_from` contracts together before implementation.

## Review the draft requirements

Start with [DK-700](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700.yaml). The links in each scenario row are proposed mappings for review. The [proposed backlinks](agent-execution-context-backlinks.json) use local node IDs within each flow. Formal approval and reconciliation of the flow records remain open.

| Outcome | Parent |
|---|---|
| Set one specialist to work on a single task with the context you hand it | [DK-700a](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a.yaml) |
| Have the task's background gathered and checked before the work begins | [DK-700b](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b.yaml) |
| Let the specialist ask for more approved context while it is working | [DK-700c](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c.yaml) |
| See which way of supplying context actually produces better work | [DK-700d](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d.yaml) |
| Install it into any repository, run it offline, and keep it working after updates | [DK-700e](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e.yaml) |
| Get the same result whether you start the run yourself or an automated flow starts it | [DK-700f](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f.yaml) |

## Deriving the requirements

- Return the root flow's node-to-AC map and a separate mapping by child flow ID. Reuse an AC for the same behavior on a parent and its expansion. Preserve branch conditions. Report missing coverage explicitly.
- Use one YAML record per behavior in the canonical AC store. Include observable prerequisites, failure effects, owners, parent edges and only the extra dependencies that exchange artifacts. Keep implementation and test design for their respective roles.
- A caller can use the installed CLI, a library call or a thin graph node. Choose a provider independently. Neither optional context stage can block the curated-input baseline when deliberately disabled.
- Package every enabled role, dependency, contract, template and policy through build, installation and update. The installed offline smoke must run the BA from an unrelated relocated consumer, keep project data intact, detect a missing asset, and preserve legacy commands.

## Contract references

The existing kernel transport wraps the role-specific [assignment](../product-truth/schemas/standalone-ba-input.schema.json) and [file manifest](../product-truth/schemas/standalone-ba-output.schema.json). A declared result alone does not publish an artifact. Validation checks each proposed file and all required links. Use a single [shared read and token allowance](../product-truth/schemas/standalone-budget.schema.json). Record one [score per comparison arm](../product-truth/schemas/standalone-evaluation.schema.json). Report provider availability separately.

The catalog and fixture cases use the following IDs. A checks the supplied-input BA. B tests preparation alone. C tests permitted and refused reads alone. D compares four context strategies against the same hidden answer. G checks replay after one file is staged. M checks installation and update. The remaining catalog IDs are planned extensions.

## Run one specialist standalone in a consumer project

[leafcutter/standalone-agent-execution](../product-truth/flows/leafcutter/standalone-agent-execution.flow.json) · Cases A, D, G, M

| Node | Given | When | Then | Draft ACs |
|---|---|---|---|---|
| `install` | an unrelated consumer project with no Leafcutter source checkout | the installer deploys Leafcutter into it | the installed offline case runs outside the checkout without credentials and uses only consumer inputs and deployed assets, including after relocation and update | [DK-700e-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-1.yaml), [DK-700e-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-2.yaml), [DK-700e-2-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-2-i.yaml) |
| `assign` | a consumer role definition, L0 and L1, standing rules, a flow with detail and notify nodes, and the linked catalog | the installer writes the assignment naming the goal, caller and allowed reading area | the assignment is accepted as one validated request and an unknown or malformed assignment is refused before any backend starts | [DK-700a-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1.yaml), [DK-700a-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1-i.yaml) |
| `prepare` | an assignment whose mandatory references all resolve | preparation is called on its own | it reports gathered with the budget used and an empty gap list, and a missing mandatory reference instead produces a named gap rather than a silent hole | [DK-700b-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-1.yaml), [DK-700b-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-3.yaml) |
| `invoke` | a valid assignment and a resolvable specialist | the runner invokes the specialist through the one versioned contract | one typed result links to the invocation, recorded versions, usage and evidence for the selected provider | [DK-700a-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2.yaml) |
| `retrieve` | a run that needs more context, with or without preparation | the specialist gathers authorized material in session | only permitted and fresh items are gathered and the run resumes once they are in hand | [DK-700c-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-1.yaml), [DK-700c-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-2.yaml), [DK-700c-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-3.yaml) |
| `validate` | a completed BA result for the detail and notify nodes | the runner checks the actual proposed YAML files | the L2 allows adding an in-stock plant and the L3 offers Notify me at zero stock, both have valid links, and a missing or invalid file prevents publication | [DK-700a-4](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-4.yaml), [DK-700a-4-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-4-i.yaml) |
| `evaluate` | one pinned case and a frozen repository snapshot | the harness runs the curated, prepared, minimal-plus-retrieval and prepared-plus-retrieval arms | each arm is scored against independent expected evidence rather than inter-arm agreement, usage is reported beside quality, and offline and live runs stay separate | [DK-700d-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-1.yaml), [DK-700d-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-1-i.yaml), [DK-700d-1-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-1-ii.yaml), [DK-700d-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-2.yaml), [DK-700d-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-3.yaml), [DK-700d-3-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700d-3-i.yaml) |
| `missingPrerequisite` from `invoke` | a required source is missing or denied by the caller grant | admission checks the assignment | the runner identifies the reference and reason, returns blocked and starts no provider | [DK-700a-2-iii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-iii.yaml) |
| `offlineBackend` from `invoke` | an offline check with network and credentials unset | the runner uses the scripted stand-in backend | the specialist completes from supplied context alone and the offline pass is never reported as live-provider proof | [DK-700a-2-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-i.yaml) |
| `retrievalRequested` from `invoke` | a run that needs more authorized context, with or without prior preparation | the specialist asks for it mid-run | the run waits with a named request and resume state, gathers only permitted and fresh items, and represents a denied item as a named disposition rather than an absent fact | [DK-700c-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-1.yaml) |
| `interruptedRetry` from `invoke` | a run interrupted part-way through writing | it is retried with the same fingerprint and a retry continuation | the partial prior write is reconciled once and never applied twice | [DK-700a-2-iv](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-iv.yaml) |
| `graphParity` from `invoke` | the same recorded assignment input | it is driven through a thin graph node instead of directly | the validated result matches the direct run and the graph surface holds no private contract | [DK-700f-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-1.yaml), [DK-700f-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-1-i.yaml) |
| `directSuppliedInput` from `assign` | a caller with curated context | the assignment is run | execution starts directly with no preparation and no in-session reads | [DK-700f-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700f-2.yaml) |
| `upgrade` from `install` | an existing install and a supported update | the update is applied | the runner and its assets are refreshed in place and the consumer's own acceptance-criteria, product truth and settings are preserved | [DK-700e-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-3.yaml) |
| `legacy` from `install` | an install that also carries unrelated legacy workflows | the runner is shipped | the legacy workflows keep working exactly as before | [DK-700e-4](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700e-4.yaml) |

## Standalone specialist wrapper

[leafcutter/standalone-agent-wrapper](../product-truth/flows/leafcutter/standalone-agent-wrapper.flow.json) · Cases A, G

| Node | Given | When | Then | Draft ACs |
|---|---|---|---|---|
| `acceptInput` | an explicitly supplied invocation | the wrapper accepts it | it is validated against its declared input contract and no scheduler, routing or planning is started implicitly | [DK-700a-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1.yaml) |
| `runSpecialist` | a valid accepted invocation | the wrapper runs the specialist on the configured backend | exactly one typed result is returned with echoed versions and usage whose cost provenance is never falsely unavailable | [DK-700a-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2.yaml) |
| `emitArtifacts` | a completed result | the wrapper emits the specialist's acceptance-criteria | they are written as separate reviewable files the store still has to accept, not applied silently | [DK-700a-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-3.yaml) |
| `unknownSchema` from `acceptInput` | an input that fails its declared schema | the wrapper validates it | the run is refused with a validation error before any backend starts | [DK-700a-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-1-i.yaml) |
| `liveBackend` from `runSpecialist` | the same contract | the run targets a live Claude Code or Codex host | it completes under one contract and the live pass is kept separate from the offline suite's claims | [DK-700a-2-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-ii.yaml) |
| `deniedWrite` from `emitArtifacts` | a proposed write outside the permitted scope | the wrapper checks the write target | the write is refused with a named denied disposition rather than dropped silently | [DK-700a-3-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-3-i.yaml) |
| `idempotentRetry` from `runSpecialist` | a run interrupted part-way through writing | it is retried with the same fingerprint | the earlier partial write is reconciled exactly once and never applied twice | [DK-700a-2-iv](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-2-iv.yaml) |

## Standalone context preparation

[leafcutter/standalone-context-preparation](../product-truth/flows/leafcutter/standalone-context-preparation.flow.json) · Cases B

| Node | Given | When | Then | Draft ACs |
|---|---|---|---|---|
| `resolveMandatory` | a goal with a defined mandatory-reference set | preparation runs on its own | every mandatory reference is resolved by identity using only permitted reads | [DK-700b-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-1.yaml) |
| `rankOptional` | a resolved permitted evidence set and ranking enabled | Jev ranks it by relevance | the order changes but no mandatory reference is added or removed | [DK-700b-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-2.yaml) |
| `reportBudgetGaps` | a completed resolution | preparation reports its result | it names the budget used and an explicit gap list and reports gathered only when every mandatory reference resolved | [DK-700b-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-3.yaml) |
| `missingMandatory` from `resolveMandatory` | an enabled preparation and an unresolvable mandatory reference | resolution runs | it reports partial or unavailable and names the gap instead of gathered-with-a-hole | [DK-700b-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-1-i.yaml) |
| `disabledPrep` from `resolveMandatory` | preparation disabled by configuration | the step is reached | no reads are performed and the disabled status is reported distinctly from unavailable | [DK-700b-1-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-1-ii.yaml) |
| `backendUnavailable` from `resolveMandatory` | an enabled reference backend that cannot answer | resolution runs | the status is unavailable and the failing backend is named, distinct from disabled and no_evidence | [DK-700b-1-iii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700b-1-iii.yaml) |

## Standalone in-session context retrieval

[leafcutter/standalone-context-retrieval](../product-truth/flows/leafcutter/standalone-context-retrieval.flow.json) · Cases C, D

| Node | Given | When | Then | Draft ACs |
|---|---|---|---|---|
| `requestRetrieval` | a running invocation, with or without prior preparation | the specialist asks for more authorized context | it issues one complete permitted request and the run waits with the state needed to resume | [DK-700c-1](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-1.yaml) |
| `gatherEvidence` | a waiting request | the runner checks scope, permission, freshness and budget | only the permitted and fresh evidence the request authorized is gathered | [DK-700c-2](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-2.yaml) |
| `resumeComplete` | an authorized gathered item | the same session resumes | it completes once incorporating the item without reopening a new session | [DK-700c-3](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-3.yaml) |
| `deniedRetrieval` from `requestRetrieval` | a request for a reference outside the grant | authorization is checked | it is recorded as a named denied disposition carrying its rule, not as an absent fact | [DK-700c-1-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-1-i.yaml) |
| `missingEvidence` from `gatherEvidence` | an authorized query that matches nothing | the gather runs | an explicit not-found is reported, kept distinct from a denial | [DK-700c-2-i](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-2-i.yaml) |
| `budgetExhausted` from `requestRetrieval` | a request made after the read budget is spent | the budget is checked | it is named budget-dropped rather than reported as missing evidence | [DK-700c-1-ii](../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700c-1-ii.yaml) |
