---
title: "Graph Questions — From the Settings to a Specialist's Answer — Sequence Diagram"
description: "L3 sequence diagram of how the graph-query skill reaches a specialist: the build looks for the three graph settings and either lists the skill in the specialist's instructions or leaves it out and says so; later the specialist loads the skill, asks one question and receives an answer with the graph's version or a failure with a next step. The graph is contacted only when a question is asked."
type: architecture
flight_level: L3-Component
diagram_type: sequence
status: draft
root: true
created: 2026-12-23
last_updated: 2026-12-23
source_ticket: null
components:
  - knowledge_management
  - skills_system
related_docs:
  - docs/architecture/components/knowledge-retrieval.md
  - docs/how-to/ask-the-project-graph.md
  - docs/acceptance-criteria/knowledge-management/KM-400-trustworthy-project-knowledge/KM-400g-5-iii.yaml
related_code:
  - scripts/skill_access.py
  - scripts/agent_skills_declaration.py
  - scripts/agent_grant_delivery.py
  - scripts/agent_preparation_delivery.py
  - scripts/build_phases_agents_skills.py
  - templates/scripts/graph_ask.py
  - templates/skills/graph-query/SKILL.md
  - knowledge/ask/cli.py
  - knowledge/environment.py
tags:
  - graph-query
  - knowledge-retrieval
  - KM-400g-5-iii
---

# Graph Questions — From the Settings to a Specialist's Answer — Sequence Diagram

Why does a specialist offer the graph questions in one project and not in another? The build
decides it, by looking for three settings. The graph itself is contacted only later, when a
specialist asks a question.

```mermaid
sequenceDiagram
    autonumber
    participant B as Build (build.py)
    participant E as Graph settings (environment or .env)
    participant I as Specialist's instructions
    participant S as Specialist
    participant C as graph_ask.py
    participant G as Project graph (Neo4j)

    Note over B,G: Install or rebuild - the graph is never contacted
    B->>B: find the skills that need graph access (graph-query)
    B->>E: look for NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD
    alt all three found
        E-->>B: found
        B->>I: list graph-query for each specialist granted it
        B->>B: print "graph questions: offered to the specialists"
    else a setting is missing or the .env file cannot be read
        E-->>B: what is missing
        B->>I: leave graph-query out
        B->>B: print "graph questions: NOT offered to the specialists" and the reason
    end
    B->>I: check that the instructions match this decision

    Note over B,G: Later, at work - only where graph-query is listed
    S->>I: read the skills on offer
    S->>S: load the graph-query skill
    S->>C: ask one question, such as tests KM-400g-1
    C->>E: look for the settings again
    alt settings or a Python package missing
        C-->>S: exit 2, no answer - the cause and what to check or install
    else ready to ask
        C->>G: look up the record, then its connections
        alt answered
            G-->>C: records and the project version they come from
            C-->>S: exit 0, the answer - last line names the graph's version
        else record unknown or of the wrong kind
            G-->>C: no usable record
            C-->>S: exit 1, the reason - if unknown, check the spelling
        else graph unreachable or nothing published
            G--xC: no usable result
            C-->>S: exit 2, no answer - the cause and a next step
        end
    end
    opt exit 2
        S->>S: search the files instead and say the graph was not available
    end
```

Parent: [Knowledge Retrieval](../components/knowledge-retrieval.md)

See also: [How to ask the project graph a relationship question](../../how-to/ask-the-project-graph.md)
for the settings, the questions and the rebuild command.

## Why a specialist does not offer the graph questions

| Reason | How to tell | What to do |
|---|---|---|
| The settings were not found | The build printed `NOT offered` and the reason | Add the settings, then rebuild |
| The settings were added after the last build | The last build printed `NOT offered` | Rebuild |
| The specialist is not granted the skill | `graph-query` is absent from `skills:` in its template, `templates/agents/<name>.md` | Nothing is wrong: its work was not judged to need the graph |

## Reading the flow

- **Found is not the same as reachable.** The build checks only that the three settings have a value. A wrong
  password or an unreachable graph shows up at the first question.
- **Where the settings are looked up.** First the process environment, then the file named in
  `LEAFCUTTER_ENV_FILE`, then the nearest `.env` file in or above the package folder. The build and the command use
  the same lookup, and `--root` moves the command's starting folder. Names with the prefix `LEAFCUTTER_` work too. For a hosted
  graph (`*.databases.neo4j.io`) a missing user name counts as `neo4j`.
- **Leaving out concerns the instructions only.** The skill's own file is still installed.
- **Settings removed after a build.** The specialist still offers the questions until the next rebuild. A question
  then ends with exit 2 before the graph is contacted.

## Legend

| Element | Meaning |
|---|---|
| Participant box | One party: the build, the settings, a specialist's instructions, the specialist, the question command, the graph |
| Solid arrow (`->>`) | A request, a lookup or a write, in time order |
| Dashed arrow (`-->>`) | A reply |
| Dashed arrow with a cross (`--x`) | No usable reply |
| Arrow from a party to itself | Work done without another party |
| `Note over` | The start of a phase and what holds during it |
| `alt` / `else` | Exactly one of the branches happens |
| `opt` | Happens only under the condition named |

## Cross-Links

- Parent: [Knowledge Retrieval](../components/knowledge-retrieval.md)
- Doing it: [How to ask the project graph a relationship question](../../how-to/ask-the-project-graph.md)
- Decision: [ADR-062](../adrs/ADR-062-standalone-knowledge-retrieval.md)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-23 [architecture-diagram-author, KM-400g-5-iii]: Created from the
  code as built. Drawn under the user's standing scaffold-free pass, decision
  dec-b10271ebb40b9eaa, because scripts/scaffold/new_arch_doc.py does not
  exist in this repository. The frontmatter takes the shape of the sibling L3
  sequence diagram c3-041, including root: true instead of parent:, because
  check-mermaid-parent-link (ARCH-LEVEL-ORDER) refuses an L3 page as the
  parent of an L3 diagram. The Legend follows c3-041, one entry per element
  used here. Build and question stay in one diagram because KM-400g-5-iii
  asks for the whole way in one picture.
====================================================================
-->
