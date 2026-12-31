---
agent_id: frontend-coder
title: 'Agent Card: frontend-coder'
description: 'Standards-enforcing frontend/UI implementation agent. Writes, edits,
  and refactors HTML, CSS, JavaScript, TypeScript, React, Vue, Svelte, and other web-layer
  files. Loads optional webapp-testing skill when installed. Embeds design principles
  directly (does NOT load the legacy frontend-design skill even if present). Delegates
  Python logic to python-coder and SQL changes to sql-coder via Stop-and-Ask rules.  Use
  when: ticket involves creating or modifying frontend/UI components, markup, or styles;
  ticket requires visual changes to a web interface; files_touched contains .tsx,
  .jsx, .vue, .svelte, .html, .css, or .scss.  See ADR-005 for the sibling-agent design
  rationale.'
type: card
status: active
created: 2026-08-13
card_version: generated
last_updated: '2026-08-13'
---
# frontend-coder

**Standards-enforcing frontend/UI implementation agent. Writes, edits, and
refactors HTML, CSS, JavaScript, TypeScript, React, Vue, Svelte, and other
web-layer files. Loads optional webapp-testing skill when installed. Embeds
design principles directly (does NOT load the legacy frontend-design skill
even if present). Delegates Python logic to python-coder and SQL changes to
sql-coder via Stop-and-Ask rules.

Use when: ticket involves creating or modifying frontend/UI components,
markup, or styles; ticket requires visual changes to a web interface;
files_touched contains .tsx, .jsx, .vue, .svelte, .html, .css, or .scss.

See ADR-005 for the sibling-agent design rationale.**

| Field | Value |
|-------|-------|
| Model | sonnet |
| Tier | phase |
| Priority | 8 |
| Portable | Yes |
| Sign-off capable | Yes |

---

## When to Use

### Spawned By

- `ticket-supervisor`
---

## Knowledge Flow

| Channel | Source | Injection Mode | Description |
|---------|--------|----------------|-------------|
| 1 | template description field | — | — |
| 3 | ticket_path from ticket-supervisor | — | — |
| 4 | pre-flight file reads | — | — |
| 5 | skills_config.json config_keys | — | — |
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

    ticket_supervisor["ticket-supervisor\n(supervisor tier)"]:::supervisor
    frontend_coder["frontend-coder\n(phase tier, priority 8)"]:::target
    research_agent["research-agent\n(utility tier)"]:::utility

    ticket_supervisor -->|dispatches| frontend_coder
    frontend_coder -->|spawns| research_agent
```
---

## Input / Output Contract

### Inputs

| Name | Type | Description |
|------|------|-------------|
| `ticket_path` | file_path | Absolute path to the ticket markdown file |

### Outputs

| Name | Type | Description |
|------|------|-------------|
| `sign_off_comment` | sign_off_comment | Sign-off comment with status: ok | blocker | handoff |

### Mutates (Side Effects)

| Name | Type | Description |
|------|------|-------------|
| `ticket_frontmatter_agents_status` | — | Sets agents.frontend-coder to signed_off or failed |
| `sign_offs_checklist` | — | Checks the frontend-coder checkbox with timestamp |
| `implementation_artifacts` | — | Files created or modified during phase execution |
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
| `webapp-testing` | conditional | After UI changes, if webapp-testing is installed and ANTIGRAVITY is unset, load it to screenshot and check console errors. |
| `signoff` | conditional | When invoked with a ticket_path, load signoff to record your phase sign-off on the ticket. |
| `graph-query` | conditional | When you need the tests or dependents of a requirement, the requirements below it, or the decisions of a component, ask the graph yourself before searching files. Open searches still go where your instructions send them. |
---

## Configuration

| Key | Required | Description |
|-----|----------|-------------|
| `ui_context_path` | No | Path to the UI context pointer file (default: docs/ui-context.md). Configurable so projects that place the file elsewhere can override at build time. |
| `frontend.project_context_path` | No | Path to PROJECT_CONTEXT.md for the frontend-coder agent (default: .agents/agents/frontend-coder/PROJECT_CONTEXT.md) |
| `frontend.optional_skills` | No | List of installed optional skill names (e.g. [webapp-testing]). Note: frontend-design is no longer an optional skill — design principles are embedded in this template. |
| `frontend.test_command` | No | Command to run the frontend test suite after changes (e.g. npm test, yarn vitest) |
---

## Contributor Notes

### Key Behavioral Patterns

| Pattern | Trigger | Behavior | Related Agent |
|---------|---------|----------|---------------|
| Stop-and-Ask | condition requiring user decision or out-of-scope action | Halt immediately. | `None` |
| Delegation to research-agent | task requiring research-agent capabilities | Delegates to research-agent via Agent tool | `research-agent` |
| Delegation to python-coder | task requiring python-coder capabilities | Delegates to python-coder via Agent tool | `python-coder` |
| Delegation to sql-coder | task requiring sql-coder capabilities | Delegates to sql-coder via Agent tool | `sql-coder` |
| Conditional Behavior | installed:** After making UI changes | invoke the webapp-testing skill by | `None` |
| Conditional Behavior | a `Delivers to:` item is ambiguous | add a one-line comment in the code and | `None` |
