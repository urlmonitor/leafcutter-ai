---
title: "KI-AR-006 — No agent is chartered to edit workflow-JS bodies, and open ACs assign that work to llm-expert, which declines it"
description: "KI-AR-006 — no agent's charter covers templates/workflows-js/*.js. llm-expert covers templates/workflows/*.md, a different directory whose name differs only by the -js suffix, yet live ACs that edit workflow-JS bodies name llm-expert as assigned_agent. python-coder accepts the work only through an owns_file_extensions entry the registry itself calls an expedient."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - agent_registry
related_docs:
  - docs/known-issues/agent-registry.md
  - docs/known-issues/README.md
---

# KI-AR-006 — No agent is chartered to edit workflow-JS bodies

> Index: [agent-registry.md](../agent-registry.md).

- **Severity:** high. Work is sent to an agent that refuses it, and the ACs that send it there
  are the specification the next implementer reads.
- **Status:** open — no AC.
- **Occurrences:** 1 (2026-09-30, while implementing a change to
  `templates/workflows-js/plan-feature.js`; first written up in PR #968, which was closed
  unmerged. This entry re-files it under a new id because #968's `KI-AR-004` is now used on
  main for a different issue.)
- **First seen:** 2026-09-30 · **Last seen:** 2026-12-14 (re-checked against origin/main `a31aa4f7`)
- **Where:** `config/agent_registry.json`: `llm-expert`'s selection expression,
  `python-coder.owns_file_extensions` and its rationale, and the absence of any agent whose
  charter names `templates/workflows-js/`.

**Symptom.** On 2026-09-30, a change to `templates/workflows-js/plan-feature.js` was
dispatched to the AC's `assigned_agent`, `llm-expert`. It declined, because its scope is agent
templates, skill bodies and `templates/workflows/*.md`. It nominated `workflow-architect`,
which also declined and said no agent in the package is chartered for workflow-JS bodies.
`python-coder` then accepted, because `owns_file_extensions` gives it `.js`.

**Mechanism: two directories whose names differ only by a suffix.**

- `templates/workflows/` holds command-prompt `.md` files. This is `llm-expert`'s declared
  surface. Its selection expression on main reads `files_touched contains
  templates/agents/*.md OR ... templates/skills/*/SKILL.md OR ... templates/workflows/*.md`.
- `templates/workflows-js/` holds the executable workflow bodies (`build-epic.js`,
  `build-feature.js`, `build-ticket.js`, `commit.js`, `create-ticket.js`,
  `fast-lane-ship.js`, `finalize-feature.js`, `plan-feature.js`, `quick-fix.js`).

A 2026-07-20 amendment changed the `assigned_agent` of a group of ACs from `python-coder` to
`llm-expert`, with the reason "the E2 workflow ENGINE". Those ACs edit
`templates/workflows-js/`, which is not `llm-expert`'s surface.

**The registry already says the ownership is provisional.** On main,
`python-coder.owns_file_extensions_rationale` reads: "'.js' is an EXPEDIENT, not a judgement
that a Python agent is the right owner of JavaScript ... The proper fix is a dedicated
workflow-author agent ... ACs for that are being authored. Revisit this entry when they
land." No workflow-author agent exists on main. Of the agent templates, only `research-agent`
and `worktree-agent` mention `templates/workflows-js/`, and only to say that `build-ticket.js`
dispatches them. Neither one is chartered to edit it. Nothing mechanical routes on `.js`
either: the hooks that read `owns_file_extensions` (`check_complexity.py`,
`check_exception_handling.py`) look up `.py` only.

**Blast radius.** Measured on origin/main `a31aa4f7` across live AC records (not superseded or
deprecated) whose `assigned_agent` is `llm-expert`:

- **41** name the `templates/workflows-js/` path in their text.
- **17** more name a workflow-JS body by filename only (`build-epic.js`, `build-ticket.js`,
  `finalize-feature.js`, `fast-lane-ship.js`, `plan-feature.js`, `commit.js`,
  `build-feature.js`, `quick-fix.js`). A sweep that greps for the directory path cannot see
  them.
- These are mention counts, so they are an upper bound: a record can name a file without
  editing it. The ones that matter most are still open. **24** are `todo` or `in_progress`:
  - Path-named (18): `ACD-300b-3`, `ACD-300b-3-i`, `BO-2100a-4`, `BO-2300a-1`, `BO-2300a-2`,
    `BO-2400a-1`, `BO-2400a-3`, `BO-2400g-2`, `BO-2400g-2-i`, `BO-2400g-3`, `BO-2400g-4`,
    `BO-2400g-4-i`, `BO-2500d-1`, `BO-2500d-1-i`, `BO-2500d-3`, `BO-2500f-3-iii`,
    `TKT-500g-2`, `TKT-500g-2-i`.
  - Filename only (6): `BO-100d-1b`, `BO-100d-2b`, `BO-1000c-2`, `BO-2100a-1`, `BO-2100a-2`,
    `TQ-500g-1-xviii`.

**Fix direction.** There are two separate pieces:

1. **Charter the surface.** Either build the dedicated workflow-author agent that the
   registry's own rationale asks for, or add `templates/workflows-js/` explicitly to an
   existing agent's declared surface. While `.js` stays on `python-coder` as an unstated
   expedient, every dispatch is a judgement call.
2. **Sweep the open records.** Correct `assigned_agent` on each, and also check
   `delivers_to`, `expects_from` and `doc_links`. The records corrected in #968 each carried
   at least one more pointer to `llm-expert` besides `assigned_agent`. **Do not write the
   sweep as a match on the path string**, or it will miss the filename-only records.

**Pattern:** `assigned_agent` read as ownership. The field names who was picked. The charter
decides what that agent will do.
