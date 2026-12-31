---
title: "KI-DK-20261223-asking-for-ideas-by-schema-is-refused — the kernel refuses a request for ideas when the caller names the ideas schema, as its own skill allows"
description: "medium — a run with requested_output_schema leafcutter.options.v1 ends blocked with no_capability, although the kernel can generate ideas. The same goal without the field reached the ideas capability."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - decision_kernel
related_docs:
  - docs/known-issues/decision-kernel.md
  - docs/architecture/components/decision-kernel.md
  - docs/how-to/run-the-decision-kernel.md
---

# KI-DK-20261223-asking-for-ideas-by-schema-is-refused — the kernel refuses a request for ideas when the caller names the ideas schema, as its own skill allows

> Filed 2026-12-23. Index: [decision-kernel.md](../decision-kernel.md).
> Filename severity is the index bucket (`low`); the grading is on the line below.

- **Severity:** medium. The run stops at once and says so, and leaving the field out works. But the
  message contradicts itself: it says that the kernel cannot serve the request and that it can
  generate ideas.
- **Status:** open. No AC.
- **Occurrences:** 1 (run `run-5cc62ea8ec0d40c4`, 2026-12-22)
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (`origin/main` `67a2f73af`):
  - `kernel/intent/roots.py`, `initial_contract()`: a schema named by the caller counts as
    `explicit`, so the goal is not classified.
  - `kernel/intent/roots.py`, `shape_root()`: the only place that turns an ideas goal into an
    `options` request. It belongs to the classified path.
  - `kernel/adapters/claude_code/SKILL.md` and `kernel/adapters/codex/SKILL.md`: tell the host to
    set `leafcutter.options.v1` when the user explicitly asks for ideas.

## Symptom

> no_capability: this kernel has no capability that can serve this request (it can decide between
> options, find evidence in this repository and generate ideas)

## Mechanism

1. The root request stays a `capability` request over `leafcutter.goal_request.v1` and asks for
   `leafcutter.options.v1`.
2. `host.generate_options`, the only capability that produces that schema, accepts only requests of
   the kind `options`.
3. The capabilities that accept the root request do not produce the schema. The recorded gap lists
   `decision` as excluded with `output_schema_mismatch`.

This was read from the code and the gap record, not proven with a test. Without the field, the same
goal (run `run-bcb0b6ce3bd04c6b`) asked which kind of answer was wanted and then reached
`host.generate_options`.

## Workaround

Leave `requested_output_schema` out and answer the kernel's question with "Suggest ideas".

## Fix direction

- When the caller names `leafcutter.options.v1`, shape the root as `shape_root()` does for a
  classified ideas goal.
- Test each of the three schemas the skill names, from the request to the first capability.
