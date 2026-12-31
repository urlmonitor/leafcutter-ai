---
agent_id: pull-request
title: 'Agent Card: pull-request'
description: 'Review-delivery agent that runs the shared review step. Takes a workspace,
  a title and a description file (drafts and writes the title and description following
  the project''s PR writing standards when none is given), runs open_pr.py once and
  relays the step''s answer unchanged in a {status, review_answer, earlier_answers}
  envelope. Inside a route''s dispatch it never stops for confirmation; when a person
  calls it directly it shows the draft and waits for an explicit yes first. Spawns
  conflict-resolver once when the step reports a rejected push, then makes one fresh
  call of the step. Use when: user types /pull-request; is in the commit->push->PR
  flow via /commit-push-pr; asks to "open a PR" or "create a pull request"; or a build
  route dispatches the review phase.'
type: card
status: active
created: 2026-08-13
card_version: generated
last_updated: '2026-08-13'
---
# pull-request

**Review-delivery agent that runs the shared review step. Takes a workspace, a title and a description file (drafts and writes the title and description following the project's PR writing standards when none is given), runs open_pr.py once and relays the step's answer unchanged in a {status, review_answer, earlier_answers} envelope. Inside a route's dispatch it never stops for confirmation; when a person calls it directly it shows the draft and waits for an explicit yes first. Spawns conflict-resolver once when the step reports a rejected push, then makes one fresh call of the step. Use when: user types /pull-request; is in the commit->push->PR flow via /commit-push-pr; asks to "open a PR" or "create a pull request"; or a build route dispatches the review phase.**

| Field | Value |
|-------|-------|
| Model | sonnet |
| Tier | phase |
| Priority | 13 |
| Portable | Yes |
| Sign-off capable | Yes |

---

## When to Use

### Spawned By

- `ticket-supervisor`
- `finalize-feature.js`
---

## Knowledge Flow

| Channel | Source | Injection Mode | Description |
|---------|--------|----------------|-------------|
| 1 | template description field | — | — |
| 3 | ticket_path from ticket-supervisor | — | — |
| 4 | pre-flight file reads | — | — |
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
    finalize_feature.js["finalize-feature.js\n(phase tier)"]:::phase
    pull_request["pull-request\n(phase tier, priority 13)"]:::target
    conflict_resolver["conflict-resolver\n(phase tier)"]:::phase

    ticket_supervisor -->|dispatches| pull_request
    finalize_feature.js -->|dispatches| pull_request
    pull_request -->|spawns| conflict_resolver
```
---

## Input / Output Contract

### Inputs

| Name | Type | Description |
|------|------|-------------|
| `workspace` | directory_path | Absolute path of the workspace (git work tree) whose current branch is delivered |
| `title_file` | file_path | Path of a caller-written title file; when absent this agent writes one |
| `body_file` | file_path | Path of a caller-written description file; when absent this agent writes one |
| `ticket_path` | file_path | Absolute path to the ticket markdown file (supervised path) |

### Outputs

| Name | Type | Description |
|------|------|-------------|
| `sign_off_comment` | sign_off_comment | Reply envelope {status: ok | blocker, review_answer, earlier_answers} and, with a ticket_path, a sign-off comment with the same status |

### Mutates (Side Effects)

| Name | Type | Description |
|------|------|-------------|
| `ticket_frontmatter_agents_status` | — | Sets agents.pull-request to signed_off or failed |
| `sign_offs_checklist` | — | Checks the pull-request checkbox with timestamp |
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
| `signoff` | conditional | When invoked with a ticket_path, load signoff to record your phase sign-off on the ticket. |
---

## Configuration

*No configuration keys declared.*
---

## Contributor Notes

### Key Behavioral Patterns

| Pattern | Trigger | Behavior | Related Agent |
|---------|---------|----------|---------------|
| Conditional Behavior | the dispatch does not carry the route marker line | show the draft and run the step only after an explicit yes | `None` |
| Conditional Behavior | the dispatch carries the route marker line | never stop for confirmation | `None` |
