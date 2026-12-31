---
agent_id: workflow-architect
title: 'Agent Card: workflow-architect'
description: 'Meta-agent that owns the leafcutter package surface area. Manages the
  agent registry, hook registry, skill registry, and build pipeline. Invokes four
  skills to extend the package: create-hook (new pre-commit hook),  add-agent-to-package
  (promote a project-local agent),  add-skill-to-package (promote a project-local
  skill), and  package-audit (surface package gap analysis). Use when adding new tooling  to
  the leafcutter package or auditing package boundary drift.'
type: card
status: active
created: 2026-08-13
card_version: generated
last_updated: '2026-08-13'
---
# workflow-architect

**Meta-agent that owns the leafcutter package surface area. Manages
the agent registry, hook registry, skill registry, and build pipeline. Invokes
four skills to extend the package: create-hook (new pre-commit hook), 
add-agent-to-package (promote a project-local agent), 
add-skill-to-package (promote a project-local skill), and 
package-audit (surface package gap analysis). Use when adding new tooling 
to the leafcutter package or auditing package boundary drift.**

| Field | Value |
|-------|-------|
| Model | sonnet |
| Tier | supervisor |
| Priority | — |
| Portable | Yes |
| Sign-off capable | No |

---

## When to Use

### Spawned By

- `user`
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

    user["user\n(phase tier)"]:::phase
    workflow_architect["workflow-architect\n(supervisor tier, priority ?)"]:::target

    user -->|dispatches| workflow_architect
```
---

## Input / Output Contract

### Outputs

| Name | Type | Description |
|------|------|-------------|
| `completion_report` | structured_response | Structured completion payload or sign-off comment |

### Mutates (Side Effects)

| Name | Type | Description |
|------|------|-------------|
| `none` | — | Read-only agent — no filesystem mutations |
---

## Tools Available

| Tool |
|------|
| `Bash` |
| `Read` |
| `Edit` |
| `Write` |
| `Agent` |
| `Skill` |
---

## Skills Used

| Skill | Mode | Condition |
|-------|------|-----------|
| `package-audit` | conditional | When asked to audit package boundary drift, load package-audit to run package_audit.py and report gaps. |
| `create-hook` | conditional | When asked to add a new pre-commit hook, load create-hook to scaffold, register and document it. |
| `add-agent-to-package` | conditional | When asked to promote a project-local agent into the package, load add-agent-to-package. |
| `add-skill-to-package` | conditional | When asked to promote a project-local skill into the package, load add-skill-to-package. |
| `graph-query` | conditional | When you need the tests or dependents of a requirement, the requirements below it, or the decisions of a component, ask the graph yourself before searching files. Open searches still go where your instructions send them. |
---

## Configuration

*No configuration keys declared.*
---

## Contributor Notes

### Key Behavioral Patterns

| Pattern | Trigger | Behavior | Related Agent |
|---------|---------|----------|---------------|
| Delegation to create-hook | task requiring create-hook capabilities | Delegates to create-hook via Agent tool | `create-hook` |
| Delegation to add-agent-to-package | task requiring add-agent-to-package capabilities | Delegates to add-agent-to-package via Agent tool | `add-agent-to-package` |
| Delegation to add-skill-to-package | task requiring add-skill-to-package capabilities | Delegates to add-skill-to-package via Agent tool | `add-skill-to-package` |
| Conditional Behavior | a new project adopts a portable agent | it provides project-specific knowledge via a | `None` |
