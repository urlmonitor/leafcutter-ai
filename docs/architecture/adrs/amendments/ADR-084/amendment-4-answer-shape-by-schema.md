---
title: "ADR-084 Amendment 4 — Claude gets the shape of an answer as a schema"
description: "Full text of Amendment 4 (2026-12-28) to ADR-084. It is part of ADR-084, not a separate ADR. It adds one exception to the call ADR-084 describes as one turn without tools: a build or planning step on Claude hands over the shape of its answer as a JSON Schema, Claude answers through its StructuredOutput tool, and the call may take three turns. The schemas stay plain JSON Schema files that name no provider."
type: "adr"
status: "active"
created: "2026-12-28"
last_updated: "2026-12-31"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - decision_kernel
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900b-2-vi.yaml
  - docs/acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900b-2-viii.yaml
related_code:
  - kernel/standalone_agent/ba/claude.py
  - kernel/standalone_agent/ba/claude_host.py
  - kernel/standalone_agent/ba/claude_model.py
  - kernel/standalone_agent/families/build_case.py
---

# ADR-084 Amendment 4 — 2026-12-28 — Claude gets the shape of an answer as a schema

> This is the full text of an amendment to
> [ADR-084: LangGraph Is Leafcutter's Orchestration Runtime](../../ADR-084-langgraph-is-the-orchestration-runtime.md).
> It is part of ADR-084, not a separate ADR, and has no ADR number of its own.

| Field | Value |
|---|---|
| Amends | The description of the Claude Code call in ADR-084's Context ("one turn, no tools"), for two answer shapes. ADR-084 §2 stands unchanged. |
| Status | Accepted (decided by BrainCandy on 2026-12-28) |
| Date | 2026-12-28 |
| Deciders | BrainCandy |
| Driven by | [DK-900b-2-vi](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900b-2-vi.yaml) |

## Context

In build run gr-build-44274598 two paid answers were refused for their form only: one held raw line
breaks inside a JSON string, the other lacked the outer object. Claude Code can take the shape of an
answer as a JSON Schema (`--json-schema`). It then adds one tool of its own, `StructuredOutput`,
checks what the model hands to it and tells the model what was wrong. That needs a tool and, after a
wrong answer, a further turn. The call allowed neither.

## Decision

A4.1 A model step whose answer is an object with `output` and `contents` MUST hand the shape of that
answer to Claude Code as a JSON Schema. The call has a limit of three turns. `StructuredOutput` is
the only tool: no other tool is offered or allowed.

A4.2 The structured answer MUST pass the same checks as an answer given as text. When Claude reports
success without a structured answer, its text is read as before. A valid text counts also when only a
remark follows it, as long as it is the only valid one and the tool was not used.

A4.3 A call that ends without an answer of that shape is a refused answer, not an unavailable
provider, also when the tool refused the answer and only text without a valid answer followed. Every
answer of the call, the tool's error and the usage are kept, and the step is not asked again by itself.
*Since 2026-12-31 there is one exception,
[DK-900b-2-ix](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900b-2-ix.yaml):
a build step that answered with text only, without `output` or `contents`, is asked once more, because
the tool had told it nothing.*

A4.4 The schemas MUST stay plain JSON Schema files that name no provider. Only the hand-over is
Claude's and lives in the Claude adapter, so another provider can use the same shapes its own way.

A4.5 The business analyst's step hands over the shape of its own answer in the same way; A4.2 and
A4.3 apply to it. *Changed on 2026-12-31 with
[DK-900b-2-viii](../../../../acceptance-criteria/decision-kernel/DK-900-token-efficient-execution/DK-900b-2-viii.yaml).
Until then the step stayed one turn without tools, because its answer has another shape. Planning
run gr-plan-98801153 stopped twice at a paid answer that lacked one key.*

## Consequences

- A wrong form costs a further turn inside the same call instead of a stopped run.
- The usage of a call adds up its turns. The token budget of a step is therefore applied per request, and the recorded size of its context
  is that of the largest request.
- A Claude Code too old for the option ends the step with a message to update it.
- The schema cannot check that the listed files match the file texts, or that a text is valid
  Python. Our own checks stay.
