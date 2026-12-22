---
title: 'Consumer discovery: standalone agent execution and separable context'
description: 'ADR-064 persona-discovery catalog for the portable standalone specialist runner and separable context-preparation capability: four attributed role-proxy discoveries consolidated into a traceable usage catalog mapped to planned evaluation cases.'
type: explanation
status: draft
created: '2026-12-20'
last_updated: '2026-12-20'
components:
  - decision_kernel
  - ac_store
  - knowledge_management
related_docs:
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-064-persona-discovery-before-feature-planning.md
  - docs/architecture/adrs/ADR-062-standalone-knowledge-retrieval.md
  - docs/architecture/components/decision-kernel.md
  - docs/how-to/run-the-decision-kernel.md
---

# Consumer discovery: standalone agent execution and separable context

## What this is

This is the ADR-064 persona-discovery catalog that **precedes** acceptance-criteria and
architecture design for the planned *portable standalone specialist agent runner* and its
*separately callable context-preparation capability*. It is the required input to
[ADR-083](../architecture/adrs/ADR-083-standalone-agent-execution-and-context.md). It is a
discovery catalog, **not** an AC store and **not** proof of implementation
([ADR-064](../architecture/adrs/ADR-064-persona-discovery-before-feature-planning.md) §4).

**Source version.** All discovery and all repository facts below were taken at
`HEAD=faf3050ca367ee67888307e11e835709beb61afb`.

**Proxy disclosure (ADR-064 §2).** The four consumer discoveries below were produced by
**agent role proxies** loading their real role templates. They are **labeled proposals**,
not interviews with human users and not empirical frequency data. Human responses, when
they arrive, take precedence over every proxy suggestion recorded here. No proxy wrote,
edited, created, or committed any file; each returned analysis only.

**Method.** One proxy per in-scope consumer role was dispatched with the feature brief, its
own role template, and the ADR-064 §2 capture checklist. Each was asked for five recurring
use types (or to record a shortfall), with the failure/partial distinction and a planned
eval-case mapping for each.

## 1. Consumers in scope and why (ADR-064 §1)

| Role (proxy) | Real template @ HEAD | Why in scope | Preserved restriction |
|---|---|---|---|
| Business Analyst | `templates/agents/business-analyst.md` | Named consumer in the brief: a BA with an L1 + flow + mock data runs one specialist to produce L2/L3 AC YAML with backlinks. | L2/L3 only; no source/test/config reads; does not own L0/L1. |
| Agent implementation | `templates/agents/python-coder.md` | Implements and depends on the runner contract; drives one specialist from a thin node; interprets `CapabilityResult`. | Python only; delegates cross-file lookup to `research-agent`; does not design ACs or own packaging. |
| Test / eval | `templates/agents/test-designer.md` | Owns the eval design the brief mandates (agent-alone / prep-alone / retrieval-alone / four-arm comparison). | Code-aware planning; may read source + tests; proposes, does not author runnable tests here. |
| Packaging / build | `templates/agents/workflow-architect.md` | **Identified** as the real packaging/build role: owns the leafcutter package surface and the build/install/update pipeline, deploy manifests, and the closure guard. | Owns package boundary and build phases; does not change runner logic. |

The brief's BA/coder/test/packaging set is treated as the in-scope roster for *this*
feature, not as ADR-064's generic five-role example. No required role template was missing.

## 2. Recorded installation need (ADR-064 §1, brief)

The user's installation need is explicit and is the spine of the packaging decision: *an
installer of Leafcutter in an **unrelated repository** must be able to run a single
specialist from the CLI — via Claude Code or Codex — with explicitly supplied context
alone, under the same versioned contract, optionally under eval, or through a thin
LangGraph node, with no source checkout, no developer paths, and no credentials for the
offline smoke.* Verified repository state bearing on this need at HEAD:

- `scripts/build.py` and `scripts/build_phases.py` contain **zero** references to `kernel`
  (grep). The runner is **not** in any deploy manifest today.
- `requirements-dev.txt` lines 53–68 declare the kernel runtime deps
  (`langgraph==1.2.12`, `langgraph-checkpoint-sqlite==3.1.1`, `langchain==1.4.3`,
  `langchain-typesafe==0.0.1a3`, `langfuse==4.16.0`, `pydantic==2.13.5`, and a Neo4j pin)
  with the in-repo comment *"kernel/ — leafcutter-ai only, NOT shipped to adopter projects
  by build.py."* This is a first-party admission that the gap this feature must close
  already exists.
- `config/package_boundary.json` contains **zero** `kernel` entries (not yet classified).
- `scripts/run_kernel.py` is a dev-tree launcher (inserts the repo root on `sys.path`); its
  own docstring scopes it to the source tree and it is not deployed from `templates/`.
- The CLI already exists: `kernel/adapters/cli.py` exposes
  `run | resume | status | cancel | gaps | decisions | entities | install-skill`, and
  `install-skill --host {claude_code,codex}` already targets both hosts the brief names.

## 3. Consolidated usage catalog

Each need keeps a **stable origin id**, its role, and its proxy provenance (ADR-064 §3).
Shared needs are cross-linked in §4 rather than silently merged. "Status" is PROPOSAL for
every entry — none is backed by observed usage (all four proxies stated this explicitly).

### Business Analyst (`templates/agents/business-analyst.md`)

- **BA-1 — Decompose one approved L1 into L2/L3, standalone.** Trigger: an L1 is approved
  with its flow + mock data. Needs back: AC YAML (id, level, Gherkin `criteria`, components,
  `depends_on` incl. parent, single `assigned_agent`, `doc_links`) plus the parent
  `covered_by` edit, and provenance of which L1/L0/flow/mock record each L2 derived from.
  *Failure vs partial:* no valid AC ⇒ blocked naming the gap; checkpoint batches ⇒ partial
  with remaining behaviors named. *Must not infer:* an empty L3 set ≠ "no edge cases"
  (may be budget-truncated); a denied `doc_link` ≠ "doc absent". → **EVAL-A**.
- **BA-2 — Call context preparation alone as a pre-flight readiness/budget/gap report.**
  Resolve mandatory references (L1, parent L0, `index.yaml`, ancestry standing ACs,
  `doc_links`, pattern inventory) deterministically and report budget + explicit gaps; no
  authoring. *Must not infer:* "budget exhausted" ≠ "no more relevant evidence"; "gap
  reported" ≠ "under-specified" (may be a permission denial). This is the core
  **denial ≠ absence** contract. → **EVAL-B**.
- **BA-3 — Run the BA specialist under eval to regression-check decomposition stability
  across context arms.** Needs per-arm `CapabilityResult` + a diff against a frozen golden
  AC set. *Must not infer:* arm agreement ≠ correctness (all arms can share one wrong
  omission — verify against the independent golden, not inter-arm consensus). → **EVAL-D**.
- **BA-4 — Decompose an L1 that relies on on-demand authorized retrieval of store-wide
  patterns mid-invocation.** Emit `implements_pattern` + complete `pattern_bindings` where a
  pattern matched; standalone criteria where none did; provenance of retrieved/matched
  patterns. *Must not infer:* "no pattern retrieved" ≠ "no pattern exists" — flag the reuse
  candidate, never silently duplicate. → **EVAL-C**.
- **BA-5 — Scope/permission/freshness enforcement check ("denial is not absence") on
  supplied context.** The runner must enumerate each supplied reference with a disposition
  (used / denied-by-scope / denied-by-permission / stale-rejected / budget-dropped) and the
  rule+version that produced it. *Must not infer:* a denied item ≠ an absent item; a
  stale-rejected flow ≠ "no flow". → **EVAL-E**.

### Agent implementation (`templates/agents/python-coder.md`)

- **CODER-1 — Headless single-specialist invocation replacing an Agent-tool spawn for
  CI/eval.** `python -m kernel run --input-file <TaskInput.json>` → one JSON envelope; pin
  `capability_id`+`version`; read `CapabilityResult.status`, paired
  `output_schema_id`+`output_payload`, echoed `versions`. *Must not infer:* exit 0 ≠ "ticket
  done" — exit 0 also covers blocked/failed/cancelled envelopes; protocol failures are exit
  2/3/4/5. → **EVAL-F**.
- **CODER-2 — Standalone context preparation replacing the coder's own ad-hoc doc scan.**
  Deterministic resolution of cited ADRs + convention docs with a budget report and an
  explicit named gaps list, honoring the coder's read restrictions (no direct Grep/Glob).
  *Must not infer:* an empty gaps list ≠ success unless every mandatory ref was confirmed
  fetched — a permission-denied ref must appear as a distinct named gap. → **EVAL-B**.
- **CODER-3 — Safe retry after an interrupted multi-file write.** Needs `attempt`,
  `input_fingerprint`, and `continuation` (`resume_reason == "retry"`) to re-apply
  idempotently and never double-apply. *Must not infer:* `COMPLETED` on attempt 2 ≠ attempt
  1's partial writes were reconciled. → **EVAL-G**.
- **CODER-4 — Map the ticket-protocol statuses (ok/handoff/blocker/question) onto the typed
  five-state `ResultStatus` lifecycle.** The `_check_*` invariants are load-bearing: BLOCKED
  names an unmet prerequisite and forbids requests/continuation; FAILED needs `error`;
  PARTIAL needs a limitation and forbids requests/continuation; WAITING needs both requests
  and `continuation_state`. *Must not infer:* BLOCKED (denial-shaped) = FAILED (retryable) —
  a BLOCKED re-dispatched as FAILED busy-loops against a dependency that will never appear.
  → **EVAL-H**.
- **CODER-5 — Evidence-backed sign-off sourced from `Usage`/`Evidence`/`Finding`, not
  narration.** Every report claim traces 1:1 to a `Finding`/`Evidence` id;
  `Usage.cost_provenance` is `reported`/`estimated`, never silently `unavailable` while a
  cost is set. *Must not infer:* a report line with no backing evidence id is the
  phantom-done failure mode. → **EVAL-I**.

### Test / eval (`templates/agents/test-designer.md`)

- **TEST-1 — Agent alone on a curated, closed evidence set.** Answer contract:
  `status=COMPLETED`, paired `output_schema_id`+`output_payload`, `evidence` ids traceable
  to the curated set, cost provenance never falsely `unavailable`. *Control:* diff evidence
  ids against the known curated id list — `COMPLETED` ≠ correct (execution success ≠
  answerability); a non-empty evidence list ≠ the output used it (declared link ≠ observed
  proof). → **EVAL-arm:curated**.
- **TEST-2 — Preparation alone resolves mandatory references and reports gaps honestly.**
  `EnrichedContext.status` ∈ {gathered, no_evidence, partial, unavailable, disabled};
  `status=gathered` only when all N mandatory refs resolve non-truncated with matching
  `content_hash`; any missing mandatory ref ⇒ partial/unavailable + a naming `limitations`
  entry, never a silent gathered-with-a-hole. *Must not infer:* large `files_scanned` ≠
  completeness (complete ≠ bounded/unknown total). → **EVAL-B / arm:prepared**.
- **TEST-3 — Interactive retrieval alone pauses and resumes on real authorization.** First
  result `WAITING` (requests + `continuation_state`); after authorization, `COMPLETED` with
  `continuation_state=None` whose `output_payload` actually incorporates the retrieved item.
  *Must not infer:* a refused budget reservation or BLOCKED ≠ "evidence doesn't exist"
  (denial ≠ absence). → **EVAL-C / arm:minimal+retrieval**.
- **TEST-4 — The four-way comparison distinguishes a genuinely better arm from a
  coincidence on the same pinned case.** All four arms receive the identical pinned goal and
  the same frozen repository snapshot; each `output_payload` is scored against a fixed
  independent answer, not against the other arms; usage/cost is reported beside quality.
  *Must not infer:* curated == prepared on one case ≠ "preparation is unnecessary" in
  general (one case ≠ bounded/unknown total). → **EVAL-D**.
- **TEST-5 — Harness integrity: a planned case stays distinct from a runnable test and from
  a recorded result, and offline/live stay separated under budget pressure.** Three distinct
  ids (plan / test / result); a `BudgetPort.reserve` refusal is distinguishable in
  `diagnostics` from any other BLOCKED/FAILED cause; the count of cases actually run is
  checked against the count planned (a case silently left "planned" shows no red). *Proxy
  self-flagged this as the lowest-confidence of its five.* → **EVAL-J**.

### Packaging / build (`templates/agents/workflow-architect.md`)

- **PKG-1 — Add the kernel runner + its runtime deps to the deploy manifest.** A portable
  subset of `kernel/` (and a deployed launcher equivalent) lands under `templates/` so a
  deploy phase copies it to the consumer with install-relative paths, plus a shipped
  `requirements` file carrying the pins currently marked "NOT shipped". *Must not infer:* a
  green package-workspace build ≠ a working clean-consumer install (the package venv already
  has langgraph/langchain). → **EVAL-K**.
- **PKG-2 — Classify the capability-registry schema, agent definitions, and optional context
  assets in `config/package_boundary.json` (zero kernel entries today).** Decide whether
  optional context assets follow the existing *runtime-discovery* convention or are
  *build-time inlined* — the two have different manifest/hashing consequences. → **EVAL-K**.
- **PKG-3 — Prove the closure guard covers every kernel **data** file (schemas, capability
  tables, type vocabularies) the runner reads at runtime, not only its imports.** Open
  question the proxy could not resolve: whether `compute_intra_package_closure`
  (`scripts/build_referential_integrity.py`) currently traverses into `kernel/` as a root at
  all. *Must not infer:* "guard passed" ≠ "no silent narrower-default fallback" — the guard
  must be confirmed to catch the silent-fallback case, not only `FileNotFoundError`. →
  **EVAL-L**.
- **PKG-4 — Prove a clean-consumer offline smoke with install-relative paths and no
  credentials.** `build.py --target-dir <tmp>`, then from a shell **outside** the source
  tree run the deployed `python -m kernel install-skill --host codex|claude_code` with
  network/keys unset; assert exit 0 and no absolute source-tree path embedded in any copied
  file. *Must not infer:* a pass sourced from the package's own venv is a **false** pass; an
  auth error at install time means "no credentials needed" is violated (a FAIL, not a
  partial); denial ≠ absence (command-ran-got-auth-error ≠ command-not-found). → **EVAL-M**.
- **PKG-5 — Keep unrelated legacy workflows usable (non-regression).** The kernel deploy
  phase is **added** to the phase sequence, not interleaved; `.build_manifest.json` hashes
  for pre-existing templates are unchanged except where the feature intentionally edits one.
  *Must not infer:* `build.py --validate` passing ≠ legacy runtime behavior unaffected. →
  **EVAL-N**.

## 4. Cross-role consolidation (ADR-064 §3 — shared needs, preserved, not narrowed)

- **Denial ≠ absence / explicit non-result dispositions** is the single most shared need:
  BA-2, BA-5, CODER-2, TEST-3, PKG-4. The runner and preparation must represent *denied*,
  *stale*, *budget-dropped*, and *out-of-scope* as distinct, named dispositions — never as
  an empty/absent result.
- **The typed five-state lifecycle as the result contract:** CODER-1, CODER-4, TEST-1,
  TEST-3, TEST-5 all depend on `completed/waiting/partial/blocked/failed` meaning exactly
  what `kernel/contracts/capability.py` enforces, and on BLOCKED (prerequisite) being
  routed differently from FAILED (retryable).
- **Preparation as a first-class, independently callable step with a budget + gaps report:**
  BA-2, CODER-2, TEST-2 converge on the same `EnrichedContext`-shaped contract; the catalog
  keeps BA's "readiness decision" framing and the coder's "replace my ad-hoc grep" framing
  as distinct motivations for one capability.
- **Clean-consumer provability as the packaging acceptance bar:** PKG-1..PKG-5 and the §2
  installation need are one thread — the decisive evidence is always a `build.py
  --target-dir` layout exercised from outside the source tree.
- **No conflicts between roles were surfaced.** One tension to carry forward: TEST-4 insists
  "better" must be scored against a fixed independent answer and never by inter-arm
  consensus, while BA-3 frames the same comparison as a stability regression check — both
  must hold (stability is necessary, not sufficient; correctness is scored against the
  golden).

## 5. ADR-064 distinction ledger (§3)

Separating the categories ADR-064 requires, drawn from the discoveries and verified state:

- **Facts absent from the authoritative source:** none asserted; the runner proposes/echoes
  provenance rather than inventing facts.
- **Facts/behavior not exposed by the index or interface:** whether `install-skill`'s
  offline install path makes any network call at all (CODER/PKG-4 clarification); whether the
  closure guard traverses `kernel/` (PKG-3).
- **Missing query/operation over available data:** a *single-capability* invocation path that
  reuses the executor boundary **without** the scheduler is not yet a CLI operation; today's
  `run` drives the full service.
- **Behavior declared but not yet verified:** retry/resume semantics against a coder's
  multi-file edit pattern (CODER-3); silent-fallback detection by the closure guard (PKG-3).
- **Execution success vs answerability:** TEST-1/TEST-4 — `COMPLETED` is not correctness.
- **Declared links vs observed proof:** TEST-1/TEST-3 — a populated `evidence`/`requests`
  list is not proof the output used it.
- **Complete vs bounded/unknown totals:** BA-1 (empty L3), TEST-2 (`files_scanned`),
  TEST-4 (one case does not generalize).
- **Offline fake pass vs live-provider proof:** TEST-1..5, CODER-1/5 — an offline
  `ScriptedJev` pass never substitutes for an explicit, separately-labeled live run.

## 6. Planned evaluation cases (ADR-064 §4 — distinct from runnable tests)

Planned only. Each carries independent expected evidence and a control that separates a
plausible-wrong result from a right one. The four comparison arms are **curated**,
**prepared**, **minimal+retrieval**, **prepared+retrieval**, run on the *same pinned case*
with a frozen repository snapshot; the default provider is an offline `ScriptedJev` fake and
any live run is a separate, explicitly-labeled case with the same id suffixed.

| Eval id | Covers | Pinned input | Independent expected evidence / control |
|---|---|---|---|
| EVAL-A | BA-1 | L1 + 3-step flow w/ 1 branch + matching mock | The branch surfaces as an L3 encoding its `condition`+`then`; wrong run emits only happy-path L2s and drops the branch. |
| EVAL-B | BA-2, CODER-2, TEST-2 | Goal citing one existing, one stale, one out-of-scope (`.py`) ref | Out-of-scope ref = **denied-by-scope** (not "missing"); stale = resolved+freshness-flagged; `gathered` only if all mandatory refs resolve. |
| EVAL-C | BA-4, TEST-3 | L1 needing a store-wide pattern **not** in the passed context | Result uses `implements_pattern` with every slot bound; wrong run restates criteria inline or leaves a slot unbound. |
| EVAL-D | BA-3, TEST-4 | USE-1 fixture + frozen golden AC set, all four arms | A known-hard edge-case L3 appears in every arm; scored vs the golden, not inter-arm; usage/cost reported beside quality. |
| EVAL-E | BA-5 | Valid L1 + `.py` ref + flow older than freshness window | Both bad refs appear with explicit denial dispositions **and** ACs built only from the valid set. |
| EVAL-F | CODER-1 | One small pre-existing ticket, all four arms | `COMPLETED` **and** the AC's real test goes green after applying the patch; `minimal+retrieval` shows more round-trips/`calls` than `prepared`. |
| EVAL-G | CODER-3 | Invocation SIGKILLed after file 1/3, then resumed | `git diff --stat` on file 1 equals the clean single-pass run (no duplication); wrong run shows a duplicated insertion at exit 0. |
| EVAL-H | CODER-4 | Three invocations: absent DB column / unhandled exception / one-of-two fixable | Each lands on the distinct intended status and a downstream adjudicator routes each differently; BLOCKED's retry counter stays 0. |
| EVAL-I | CODER-5 | One live invocation per status value | Every report claim maps to a `Finding`/`Evidence` id; live-arm `cost_provenance == reported`; a claim with no backing id fails a mechanical cross-check. |
| EVAL-J | TEST-5 | The harness's own case manifest as a fixture | Plan/test/result ids are distinct; a budget-exhaustion sub-case names the resource in `diagnostics`; run-count == planned-count. |
| EVAL-K | PKG-1, PKG-2 | `build.py --target-dir <tmp>` from a dir with no source checkout | Deployed files present with install-relative paths; grep the copied files for any absolute source-tree path as a negative control. |
| EVAL-L | PKG-3 | Deployed kernel with one schema/data file renamed in `<tmp>` only | Runner fails **loud** (named path, non-zero exit), not a silent narrower-default degrade. |
| EVAL-M | PKG-4 | Clean consumer, network/keys unset, cwd outside source tree | `install-skill` exit 0; `find` for `leafcutter-ai*` before the smoke returns nothing; auth-at-install is a FAIL. |
| EVAL-N | PKG-5 | Two layouts, built with and without the kernel phase | Non-kernel files are byte-identical; one unrelated legacy flow behaves identically in both. |

## 7. Planning decisions for the seven discovery questions

These are proposed defaults for the feature derived from [ADR-083](../architecture/adrs/ADR-083-standalone-agent-execution-and-context.md), the [prerequisite review](agent-execution-context-prerequisites.md) and the [pinned fixture](../../eval/standalone-agent/cases.json). The original role proposals above remain discovery evidence.

1. The installer invokes one specialist from the CLI. The thin node, CLI and eval harness call the same library entry. The full scheduler remains an optional caller.
2. Ship the minimal runtime dependency set for each advertised mode. No Neo4j or Jev dependency for explicit inputs. Include the role, instructions, schemas and entry point in the clean-install proof.
3. Enforce the intersection of role, caller, workspace and invocation grants on each read. A grant can be narrower than the role. No implicit expansion. If permission is pending the tool supplies no contents. Resume only on a recorded decision for that request.
4. For this comparison only, use the same allowance of 25 reads, 40,000 tokens and 180 seconds per fresh run. The two stages share one budget. These are fixture values, not global defaults.
5. A configuration switch gives disabled. An enabled source that cannot be reached gives unavailable. Reserve no_evidence for a completed search. Denial and staleness retain their own dispositions.
6. Direct static analysis traverses kernel imports. The current deployment manifest omits them and some reads are dynamic. Check the deployed tree and deliberately remove an asset in a disposable copy.
7. Document any network needed to obtain dependencies separately. The installed offline smoke must run with network and credentials unavailable.

The compact test pack narrows the original proxy examples. EVAL-A uses one detail step and one branch. EVAL-B and C isolate preparation and lookup. EVAL-D compares four arms for the same assignment. EVAL-G interrupts the first of two BA files and checks contents. EVAL-M runs the installed specialist. The remaining catalog entries still describe planned coverage.

## 8. Gaps and honesty notes

- Every entry is a **proxy proposal**; none is observed usage or empirical frequency.
- No BA shortfall; CODER, TEST, PKG each produced five substantiable uses. TEST-5 is
  self-flagged lowest-confidence (a check *on* the eval process, not *of* the feature).
- The BA proxy did not read source, the AC store, or product-truth artifacts (limited discovery inputs); its dispositions are reasoned from its template and the brief only.
- This catalog does not itself create or amend any AC, ticket, flow, or mock-data record.
  AC derivation and the planned→runnable eval transition are downstream work governed by the
  normal AC-driven path.
