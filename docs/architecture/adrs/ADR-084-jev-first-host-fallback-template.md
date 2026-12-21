---
title: "ADR-084: One Reusable Jev-First, Host-If-Unsure Template for Every Jev Node"
description: "Every kernel node that asks Jev MUST go through one shared subgraph template that asks Jev first and sends the identical question to a pluggable host answerer when Jev's answer is unsure, with a per-node engine setting and recorded provenance. Jev-only defaults are held until Jev wins a paired held-out eval, because retrieval-needs Jev scored 0/16 where the host scored 16/16."
type: adr
status: draft
created: "2026-12-21"
last_updated: "2026-12-21"
deciders:
  - Hendrik
components:
  - decision_kernel
  - knowledge_management
related_docs:
  - docs/architecture/adrs/ADR-053-intelligence-selection-deterministic-jev-llm-human.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-052-capabilities-replace-agents-prompts-are-compiled.md
  - docs/architecture/adrs/ADR-055-capability-registry-starts-empty.md
  - docs/architecture/components/decision-kernel.md
  - docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700.yaml
related_code:
  - kernel/capabilities/decision/jev_support.py
  - kernel/capabilities/decision/assess.py
  - kernel/capabilities/decision/executor.py
  - kernel/capabilities/decision/combine.py
  - kernel/capabilities/research/collect.py
  - kernel/capabilities/research/planning.py
  - kernel/capabilities/research/needs.py
  - kernel/capabilities/retrieval/rerank.py
  - kernel/capabilities/host/base.py
  - kernel/capabilities/host/retrieval_needs.py
  - kernel/providers/base.py
  - kernel/providers/jev_errors.py
  - kernel/contracts/capability.py
  - kernel/scheduler/routing.py
  - kernel/intent/classify.py
  - config/kernel_config.default.json
  - config/kernel_config.schema.json
---

# ADR-084: One Reusable Jev-First, Host-If-Unsure Template for Every Jev Node

## Status

| Field | Value |
|---|---|
| Status | Proposed |
| Date | 2026-12-21 |
| Deciders | BrainCandy |
| Confirmed 2026-12-21 | The user confirmed four calls this ADR makes beyond the original request: routing and intake come under the template in later ACs (§1); the template runs before `host.synthesize`, and both stay (§8); the host answers the whole batch, never a mix (§4); a decided answer below a two-way cut is not unsure (§3). |
| Author | `adr-author`, recording the user's decision of 2026-12-20/21 |
| Supersedes | None |
| Implementation | Planning only. Nothing below is built. The ACs derived from this ADR are written now; the build waits for the DK-700 live adapter (§9). |

## Context

[ADR-053](ADR-053-intelligence-selection-deterministic-jev-llm-human.md) decides which
mechanism answers a question: deterministic code, Jev, an LLM or a human. Its §6 says an
uncertain model answer MUST NOT pass silently, and its §7 says every `jev` check MUST declare
where an uncertain answer goes (the illustrative `on_uncertain` key, whose schema
[ADR-052](ADR-052-capabilities-replace-agents-prompts-are-compiled.md) owns). ADR-053 does not
say *how* a node implements that step. Today every node wires it differently, or not at all.

**How the kernel asks Jev today** (verified on `main` at `2dfb46265`):

- Capability nodes call one helper, `ask_jev` in `kernel/capabilities/decision/jev_support.py`.
  Its callers are `kernel/capabilities/decision/assess.py` (the assessment batch),
  `kernel/capabilities/decision/executor.py` (the precedent judgement),
  `kernel/capabilities/research/planning.py` (`plan_needs`),
  `kernel/capabilities/research/collect.py` (`evaluate`: conflict, answerability) and
  `kernel/capabilities/retrieval/rerank.py` (relevance).
- `ask_jev` turns every provider problem into a stopped invocation and never retries on another
  engine: a cancelled run or an exhausted budget becomes `blocked` (`cancelled`,
  `budget_exhausted`, including `JevBudgetExhausted` from `kernel/providers/jev_errors.py`);
  `JevUnavailable` becomes `failed` `provider_unavailable` (retryable); `JevInvalidResponse`
  becomes `failed` `invalid_provider_response`; `JevPayloadTooLarge` becomes `failed`
  `payload_too_large`.
- Jev answers are typed in `kernel/providers/base.py`: `NoulAnswer` (probability),
  `ChoiceAnswer` (choice plus distribution), `ScoreAnswer`, each with an optional `confidence`.
  There is no abstain or refusal field.
- Each caller then applies its own thresholds from configuration. Some have a three-way band:
  `combine._outcome` in `kernel/capabilities/decision/combine.py` maps a satisfies probability
  to pass / fail / uncertain, and uncertainty becomes `needs_synthesis`, which sends a
  `synthesis_request.v1` to `host.synthesize` (ADR-053 §8). Others have a two-way cut: the
  sufficiency check (`pass` or `uncertain` → `needs_evidence`), `plan_needs` (required /
  supporting / not needed), `apply_answers` in `collect.py` (answered or downgraded to partial)
  and rerank (kept or dropped at `relevance_threshold`). None of these callers reads
  `confidence` except to record it.
- Two Jev callers do **not** go through `ask_jev` and are not capability nodes: routing
  (`kernel/scheduler/routing.py`, `_assess_chunk`) and intake classification
  (`kernel/intent/classify.py`). Both call `jev.assess` directly, map provider errors to an
  `unavailable` outcome, and map low confidence to `insufficient_context`.
- Retrieval needs on `main` (`kernel/capabilities/research/needs.py`) asks only the host: `_host`
  issues an `interpret_retrieval_needs` request to `host.retrieval_needs`
  (`kernel/capabilities/host/retrieval_needs.py`) and `_wait` returns a `waiting`
  `CapabilityResult` that carries the `RequestProposal` and `continuation_state`.
- The unmerged `docs/retrieval-interpretation-truth` worktree (uncommitted state on
  2026-12-21; files `kernel/capabilities/research/needs.py` and the untracked
  `needs_assessment.py`, `needs_questions.py`, `needs_applicability.py` there) switches fresh
  interpretations to Jev: `interpret` hard-wires `NeedsContinuation(engine="jev")`, and
  `needs_assessment.py` says "Execute and normalize one Jev retrieval-needs decision without
  fallback". Its `_noul` and `_choice` gates mark an answer `uncertain` / `unknown` when
  `confidence` is below `routing.min_confidence` or the chosen probability is below
  `routing.min_selected_probability`; an unsure result becomes a `partial` "unresolved"
  result, never a host call.

**Why decide now.** In four tuning runs retrieval-needs Jev scored **0/16 strict**; the host
scored **16/16** in a separate run. There was no held-out question set and no paired run, so the
numbers do not prove the host is better. They do show that a Jev-only node with no fallback
returns "unresolved" where a host answer was available. Each new Jev node would otherwise
re-implement (or skip) the fallback in its own way, and an eval could not tell which engine
produced an answer.

[ADR-083](ADR-083-standalone-agent-execution-and-context.md) plans the live adapter that
launches one specialist through Claude Code CLI or Codex CLI (DK-700,
`docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/`). That adapter is
the later host answerer this template plugs into.

```mermaid
flowchart TD
  N["Kernel node with a bounded question\n(state + questions)"] --> E{"engine setting"}
  E -- "host" --> H
  E -- "jev or jev_then_host" --> J["ask Jev\n(ask_jev, budgeted)"]
  J --> U{"unsure? (§3)"}
  U -- "no" --> R["node's own outcome logic\n(provenance: engine=jev)"]
  U -- "yes, engine=jev" --> X["node's existing uncertain /\ninsufficient outcome\n(provenance: host_skipped)"]
  U -- "yes, engine=jev_then_host" --> H["host answerer port (§4)\nsame state + same questions"]
  H -- "today" --> W["durable host wait:\nWAITING CapabilityResult\n+ RequestProposal + continuation_state"]
  H -- "after DK-700" --> L["live adapter:\nClaude Code CLI / Codex CLI"]
  W --> V{"host answer valid\nand not unsure?"}
  L --> V
  V -- "yes" --> R2["node's own outcome logic\n(provenance: engine=host, reason)"]
  V -- "no" --> X
```

## Decision

### 1. One shared template; no per-node wiring

Every kernel capability node that asks Jev MUST obtain its answer through one shared, reusable
"Jev first, host if unsure" subgraph template. A node MUST NOT wire its own fallback, its own
host request for the same question, or its own engine switch. The template MUST reuse `ask_jev`
(`kernel/capabilities/decision/jev_support.py`) for the Jev call, so budget reservation, usage
accounting and cancellation stay in one place; it MUST NOT add a second Jev client.

The template covers these nodes, each identified by a stable node id:

| Node id | Code today |
|---|---|
| `decision.assess` | `kernel/capabilities/decision/assess.py` (`assess`) |
| `decision.precedent` | `kernel/capabilities/decision/executor.py` (precedent judgement) |
| `research.plan_needs` | `kernel/capabilities/research/planning.py` (`plan_needs`) |
| `research.evaluate` | `kernel/capabilities/research/collect.py` (conflict / evaluable / answers batch) |
| `retrieval.rerank` | `kernel/capabilities/retrieval/rerank.py` (relevance batches) |
| `research.interpret_needs` | `kernel/capabilities/research/needs.py` (retrieval-needs interpretation; Jev path on the unmerged `docs/retrieval-interpretation-truth` worktree) |

When the retrieval-needs Jev path merges, its hard-wired `engine="jev"` and its "no fallback"
behaviour MUST be replaced by this template; it MUST NOT merge as a second, node-local engine
switch.

Routing (`kernel/scheduler/routing.py`) and intake (`kernel/intent/classify.py`) also ask Jev,
but outside a capability invocation, so the durable host wait of §4 cannot serve them as it
stands. They MUST NOT gain their own host fallback wiring. Bringing them under the template
needs its own ACs once the host answerer port can serve a caller without a
`CapabilityInvocation` (§4).

### 2. Per-node engine setting

Each node in §1 MUST have an `engine` setting with exactly three values, read from the kernel
configuration (`config/kernel_config.default.json`, validated by
`config/kernel_config.schema.json`) under `jev_fallback.nodes.<node id>.engine`:

| Value | Meaning |
|---|---|
| `jev_then_host` | **Default.** Ask Jev. If the answer is unsure (§3), ask the host answerer the same question (§4). |
| `jev` | Ask Jev only. The host fallback is switched off **for this node**; the node itself still runs. An unsure Jev answer MUST become the node's existing uncertain or insufficient outcome (§5). It MUST NOT be passed on as a decided answer. |
| `host` | Skip Jev and ask the host answerer directly. |

A missing setting MUST mean `jev_then_host`. An unknown value MUST be rejected when the
configuration is loaded. A key under `jev_fallback.nodes` that names no known node id (a typo
such as `decision.asess`) MUST also be rejected at load, naming the key, so a typo can never
leave the real node silently on the default (user decision, 2026-12-21). The setting MUST be recorded in the trace of every call (the kernel
already records configuration in traces; `kernel/config.py`).

If the host is disabled (`host.enabled: false` in `config/kernel_config.default.json`), a
`jev_then_host` node MUST behave as `jev` and MUST add a limitation saying the host fallback was
unavailable. A `host` node with the host disabled MUST return its existing uncertain or
insufficient outcome with that limitation; it MUST NOT silently fall back to Jev.

### 3. What "unsure" means

A Jev answer is **unsure** when any of the following holds. The categories come from what
`ask_jev` and its callers actually see (§Context). Each one is recorded as a reason code (§6).

| Reason code | Condition | Where it comes from today |
|---|---|---|
| `low_confidence` | An answer carries `confidence` below the node's configured minimum confidence. Where a node requires a confidence (as the retrieval-needs `_choice` gate does), a missing `confidence` also counts. | `confidence` on `NoulAnswer` / `ChoiceAnswer` / `ScoreAnswer` (`kernel/providers/base.py`); gates in retrieval-needs `_noul` / `_choice` |
| `undecided_band` | A probability falls in the node's own **three-way** uncertain band (between `1 - t` and `t`), or the chosen option of a choice answer has a probability below the node's minimum selected probability. | `combine._outcome` (`kernel/capabilities/decision/combine.py`); retrieval-needs `_noul` / `_choice`; routing's `min_selected_probability` |
| `technical_unresolved` | The node's normaliser classifies the answer as unresolved for a technical reason rather than as a semantic answer, for example retrieval-needs `uncertain.*` or `catalog_coverage_uncertain`. | retrieval-needs `normalize_needs` / `_accepted` on the unmerged worktree |
| `invalid_response` | The answer is malformed or does not fit the submitted questions: missing or extra answer ids, wrong answer kind, an unoffered choice, an incomplete or invalid distribution. | `JevInvalidResponse` → `invalid_provider_response` in `ask_jev`; checks in `JevResult.noul` / `.choice` and `normalize_needs` |
| `jev_unavailable` | Jev cannot be reached, rejects credentials, or times out. | `JevUnavailable` → `provider_unavailable` |
| `jev_budget_exhausted` | The Jev call budget cannot cover the batch, or runs out mid-batch. | `budget_exhausted` from `ask_jev`, `JevBudgetExhausted` |
| `payload_too_large` | The question cannot be sent to Jev because the state exceeds `jev.max_state_chars`. | `JevPayloadTooLarge` |
| `abstain` | Jev explicitly declines to answer. Jev's answer contract has no such field today; if a provider version adds one, it counts here. | none today (`kernel/providers/base.py`) |

These are **not** unsure, and the template MUST NOT send them to the host:

- A **decided** answer below a **two-way** cut. A confident "evidence is not sufficient", "not
  needed" or "not relevant" is an answer. The node's existing routing for it stays: for example
  `needs_evidence` → retrieval / research → Jev again (ADR-053 §3), a downgrade to `partial` in
  `collect.apply_answers`, or a dropped rerank candidate. The host step does not replace the
  evidence path.
- An accepted semantic "unknown" or "none" choice that the node offers as a real answer (for
  example `missing: none` in `assess.py`). Retrieval-needs `_uncertain_choice` already draws this
  line.
- A **cancelled** run (`cancelled` in `ask_jev`). It stays `blocked`.

### 4. The host answerer is a pluggable port; the question is identical

The template MUST send the host **the same question with the same inputs**: the identical
`JevBatch` state and the identical question set (ids, kinds, offered choices, criteria,
template ids and versions) that Jev received or would have received. The host request MUST
carry the batch's `input_fingerprint()` (`kernel/providers/base.py`). The template MUST NOT
re-word the question, add evidence or drop questions before the host step. The host answers the
whole question set; the template MUST NOT merge some Jev answers and some host answers into one
result.

The host is reached through one **host answerer port** with replaceable implementations. The
template MUST depend only on the port:

1. **Durable host wait (today).** The node returns a `waiting` `CapabilityResult`
   (`kernel/contracts/capability.py`) carrying one `RequestProposal` for the host and a
   `continuation_state` that holds the original batch, its fingerprint, the engine setting, the
   unsure reason codes and the Jev usage already spent. This is the pattern of `_host` / `_wait`
   in `kernel/capabilities/research/needs.py`. On resume, the template MUST check that the
   fingerprint is unchanged (as `interpret` there checks the original question and scope),
   consume exactly the one current host answer, and MUST NOT call Jev again.
2. **Live adapter (after DK-700).** The [ADR-083](ADR-083-standalone-agent-execution-and-context.md)
   §5 adapter that launches one specialist through Claude Code CLI or Codex CLI and returns one
   `CapabilityResult`. Plugging it in MUST NOT change the template or any node.

The host answer MUST be validated deterministically against the same answer contract as a Jev
answer (answer ids, kinds, offered choices, distributions) and against the node's
`submission_violations` check where one exists (`kernel/capabilities/host/base.py`). A host
answer that is invalid, or that is itself unsure under §3, MUST become the node's existing
uncertain or insufficient outcome (§5). The template MUST ask the host at most once per Jev
attempt; it MUST NOT loop between engines.

**No new external reach.** [ADR-083](ADR-083-standalone-agent-execution-and-context.md) §8
holds. The template grants no new permission to contact an external service, send repository
context, publish records or change access rights. The host receives only what the node already
sends Jev, under the existing data policy (`data_policy.send_repo_excerpts_to_jev` applies to
the host request too until a separate decision says otherwise) and the existing
`host.max_input_chars` limit. The host step MUST reserve budget through the existing budget port
before it is issued.

### 5. An unsure answer never passes silently

This is the concrete form of ADR-053 §6 and §7. Every node in §1 MUST map "unsure and no usable
host answer" to an outcome it already has, never to a guessed answer:

| Node id | Existing uncertain / insufficient outcome |
|---|---|
| `decision.assess` | `combine` verdicts (`needs_synthesis`, `needs_human`, `needs_evidence`) as today; a provider failure keeps its `blocked` / `failed` result |
| `decision.precedent` | Precedent not judged, with a limitation (as `executor.py` does for `budget_exhausted` today) |
| `research.plan_needs` | Baseline needs (`baseline_needs`) with a limitation |
| `research.evaluate` | Need stays `partial` with a limitation |
| `retrieval.rerank` | Fallback to term-hit ranking with a limitation (as for data-policy withholding today) |
| `research.interpret_needs` | `partial` "unresolved" result (`unresolved` in `needs.py`) |

Where a node's existing outcome for a provider failure is `failed` or `blocked`, that stays the
outcome under `jev`, and under `jev_then_host` when the host also fails. The ACs for each node
MUST name its outcome; the table above is the starting mapping, not a new outcome set.

### 6. Provenance on every answer

Every answer the template returns MUST record:

- `engine`: `jev` or `host_llm` (which engine produced the answer the node used; spelled
  `host_llm` to match the existing retrieval-needs `engine` field, so saved outputs stay valid;
  the §2 setting value stays `host`; user decision, 2026-12-21);
- `engine_setting`: the node's configured value (§2);
- `host_reason`: the §3 reason codes that sent the question to the host, or `null`;
- `host_skipped`: the reason the host was not asked although Jev was unsure (`engine_setting=jev`,
  host disabled, host budget refused), or `null`;
- `unsure_reasons`: the §3 reason codes for every unsure Jev answer, whether or not the host was
  then asked (empty when Jev was sure or not asked), so a skipped fallback still shows why Jev
  was unsure (user decision, 2026-12-21);
- the batch `input_fingerprint`, the Jev answer (or its error code) when Jev was asked, and the
  usage of both engines.

The full record (lists and the Jev answer included) MUST appear in the trace span. The node's
result diagnostics MUST carry its flat scalar part (`engine`, `engine_setting`, `host_skipped`,
the fingerprint, and the reason lists joined into comma-separated strings), because
`CapabilityResult.diagnostics` accepts only flat scalars and is not widened (user decision,
2026-12-21). Either place lets an eval pair Jev and host answers to the same fingerprint. The retrieval-needs output already carries an
`engine` field (`kernel/contracts/retrieval_needs.py`); the template's provenance MUST be
compatible with it, not a second field with a different meaning.

### 7. Jev-only defaults are held until a paired held-out eval

No node's default MUST be switched to `jev` until Jev passes a side-by-side eval against the
host that meets all of these:

- **Held-out questions** that were never used to tune Jev's questions, thresholds or prompts.
- **Paired runs:** Jev and the host answer the same questions with the same inputs, matched by
  `input_fingerprint`.
- **Repeats:** each question is run several times per engine, so the spread is measured, not
  just one score.
- Scored against expected answers written outside both engines (as ADR-083 §6 requires for its
  evals), never by agreement between the engines.

The hold binds the shipped default only; a user's own configuration can still set `engine: jev`
for a node before the eval passes. The pass bar for each node MUST be set in that node's eval AC.

### 8. Fit with ADR-053 and ADR-083

- This ADR is the reusable implementation of ADR-053 §7's `on_uncertain` step for the "host"
  destination. It does not change ADR-053's mechanism choice: a question goes to Jev because it
  is a bounded judgement; the host step only covers Jev's unsure answers to that same bounded
  question.
- ADR-053 §3's rule "ask Jev again only after the evidence has changed" holds. Asking the host
  is a different mechanism, not a repeat. The template MUST NOT re-ask Jev with unchanged inputs
  after the host answers.
- ADR-053 §6 holds for host answers too: a host answer is a model answer, not verification.
- ADR-053 §8's `needs_synthesis` → `host.synthesize` path stays. The template's host step
  answers the assessment questions; `host.synthesize` still runs when `combine` finds the decided
  answers conflicting or still uncertain.
- ADR-083 supplies the later host answerer (§4) and its §8 reach limits apply unchanged.

### 9. Build order

This ADR and the ACs derived from it are written now. The build MUST wait until the DK-700 live
adapter exists (`docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/`),
so the port is built against both implementations at once. Until then, nodes keep their current
behaviour.

## Consequences

### Positive

- One place decides what "unsure" means and what happens next, so a new Jev node gets the
  fallback by using the template, not by copying wiring.
- The retrieval-needs result shows the cost of the current gap: a Jev-only node returns
  "unresolved" when a host answer was available. With `jev_then_host` as default, that node
  gets the host answer instead.
- Recorded provenance makes Jev-vs-host comparisons possible on real traffic, which §7 needs.
- Switching the host from the durable wait to the live CLI adapter touches no node.

### Negative

- Every unsure answer now costs a host call as well as a Jev call. Under the durable wait it
  also costs a pause until a host answers.
- The `decision` capability gains a second host touchpoint (the template's re-ask of the
  assessment, before `host.synthesize`). The ACs must keep the two from asking the host the
  same thing twice.
- The template asks the host the whole batch when one answer in it is unsure. For large batches
  (rerank, assessment) this sends more to the host than strictly needed.
- Routing and intake stay outside the template until the port can serve a caller without a
  capability invocation.

### Operational

- **Open consequence for the DK-700 adapter:** launching a Claude Code CLI or Codex CLI
  specialist unattended has a cost per launch and needs a permission model for running without a
  person present. Neither is settled here. The adapter's ACs MUST state both before
  `jev_then_host` runs against the live adapter by default.
- The `jev_fallback.nodes.<node id>.engine` keys need schema entries and defaults in
  `config/kernel_config.default.json` and `config/kernel_config.schema.json`.
- Evals need a held-out question set per node and an expected-answer set written outside both
  engines (§7). Neither exists today.
- The 0/16 vs 16/16 figures come from unpaired tuning runs. They justify holding the Jev-only
  default; they are not evidence that the host is more accurate.

## Alternatives

- **Keep per-node wiring.** Rejected. Each node would define "unsure" and the host request in its
  own way, as retrieval needs already does (host-only on `main`, Jev-only with "no fallback" on
  the unmerged worktree). Evals could not compare engines across nodes, and a node that skips the
  fallback would only be found after it returned "unresolved".
- **Make Jev-only the default now.** Rejected. The only measurement (0/16 strict for Jev, 16/16
  for the host, unpaired, no held-out set) gives no basis for trusting Jev alone, and a Jev-only
  unsure answer ends as "unresolved" even when a host could answer.
- **Make host-only the default (skip Jev).** Rejected. It drops Jev's bounded, cheap judgement
  for every question, including the ones it answers confidently, and leaves no traffic from
  which Jev could ever be evaluated against the host.
- **Send unsure answers to a human instead of the host.** Rejected. ADR-053 §1 reserves the
  human for preference, authority and risk acceptance. A Jev answer that is unsure about a
  bounded judgement is a question an LLM can answer; sending it to a person costs a person's time
  for a question that is not theirs.
- **Have `ask_jev` itself fall back to the host.** Rejected. `ask_jev` returns a `JevResult` or
  stops the invocation; it cannot return a durable `waiting` result, and it does not know a
  node's thresholds, so it could not tell an unsure answer from a decided one.

## References

- [ADR-053 — Intelligence Selection](ADR-053-intelligence-selection-deterministic-jev-llm-human.md) §3, §6, §7, §8
- [ADR-083 — Standalone Agent Execution and Separable Context](ADR-083-standalone-agent-execution-and-context.md) §5, §6, §8
- [ADR-052 — Capabilities Replace Agents](ADR-052-capabilities-replace-agents-prompts-are-compiled.md) (owns the `on_uncertain` schema)
- [ADR-055 — Capability Registry Starts Empty](ADR-055-capability-registry-starts-empty.md)
- [DK-700 — standalone agent execution ACs](../../acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700.yaml)
- [Decision kernel component](../components/decision-kernel.md)
