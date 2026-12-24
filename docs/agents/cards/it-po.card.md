---
agent_id: it-po
title: 'Agent Card: it-po'
description: 'IT Product Owner — technical enrichment agent for the v3 AC pipeline.
  Operates AFTER the BA has produced L2/L3 AC YAML files. Enriches each AC with technical
  fields: assigned_agent, declared_files (the files the change edits or creates),
  it_requirements, estimated_complexity, delivers_to/expects_from contracts, doc_links
  to architecture documents, and the test intent (test_intent / test_required): per
  outcome clause, whether a test is needed and why. It writes no test design.  Does
  NOT create tickets. Does NOT modify the BA''s criteria field. Uses architecture
  docs, component registries, and agent registries to understand the technical landscape.
  Splits ACs when technical boundaries reveal multi-agent work.  Use when: the BA
  has produced L2/L3 AC files and the pipeline needs technical enrichment before implementation
  agents can begin work.  This agent operates on AC YAML files directly.'
type: card
status: active
created: 2026-08-13
card_version: generated
last_updated: '2026-08-13'
---
# it-po

**IT Product Owner — technical enrichment agent for the v3 AC pipeline. Operates
AFTER the BA has produced L2/L3 AC YAML files. Enriches each AC with technical
fields: assigned_agent, declared_files (the files the change edits or
creates), it_requirements, estimated_complexity,
delivers_to/expects_from contracts, doc_links to architecture documents, and
the test intent (test_intent / test_required): per outcome clause, whether
a test is needed and why. It writes no test design.

Does NOT create tickets. Does NOT modify the BA's criteria field. Uses
architecture docs, component registries, and agent registries to understand
the technical landscape. Splits ACs when technical boundaries reveal
multi-agent work.

Use when: the BA has produced L2/L3 AC files and the pipeline needs technical
enrichment before implementation agents can begin work.

This agent operates on AC YAML files directly.**

| Field | Value |
|-------|-------|
| Model | opus |
| Tier | utility |
| Priority | — |
| Portable | Yes |
| Sign-off capable | No |

---

## When to Use
---

## Knowledge Flow

| Channel | Source | Injection Mode | Description |
|---------|--------|----------------|-------------|
| 1 | template description field | — | — |
| 6 | project files read during execution | — | — |
| 7 | bash command output (git, build, tests) | — | — |
| 8 | PROJECT_CONTEXT.md | — | — |
---

## Spawn and Dependency

```mermaid
flowchart TD
    classDef supervisor fill:#dbeafe,stroke:#2563eb,stroke-width:2px
    classDef phase fill:#d1fae5,stroke:#059669,stroke-width:2px
    classDef utility fill:#f3f4f6,stroke:#4b5563,stroke-width:2px
    classDef target fill:#fee2e2,stroke:#dc2626,stroke-width:3px

    it_po["it-po\n(utility tier, priority ?)"]:::target

```
---

## Input / Output Contract

### Outputs

| Name | Type | Description |
|------|------|-------------|
| `completion_report` | structured_response | Structured completion payload or sign-off comment |
| `requirement_records` | record_fields | the enriched requirement records (assigned_agent, declared_files, it_requirements, estimated_complexity, delivers_to, expects_from, doc_links, test_intent or test_required, and the reference-file-pending marker on package-surface records) |

### Mutates (Side Effects)

| Name | Type | Description |
|------|------|-------------|
| `requirement_records` | — | Edits the technical fields of a requirement record, field by field; never criteria |
---

## Tools Available

| Tool |
|------|
| `Read` |
| `Write` |
| `Edit` |
| `Bash` |
| `Skill` |
---

## Skills Used

| Skill | Mode | Condition |
|-------|------|-----------|
| `knowledge-query` | conditional | Use when you need to search a keyword across agents, skills, docs and ADRs for component context. |
| `graph-query` | conditional | When you need the tests or dependents of a requirement, the requirements below it, or the decisions of a component, ask the graph yourself before searching files. Open searches still go where your instructions send them. |
---

## Configuration

*No configuration keys declared.*
---

## Contributor Notes

### Key Behavioral Patterns

| Pattern | Trigger | Behavior | Related Agent |
|---------|---------|----------|---------------|
| Conditional Behavior | you need to understand implementation details to assign work | the architecture | `None` |
| Conditional Behavior | a file is absent | unreadable, binary, or exceeds 50 KB | `None` |
