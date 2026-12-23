---
title: "Shared Commit Step — Callers and the Commit Agent's Role — Component Diagram"
description: "L3 component diagram of committing after the BO-4500a migration, in three layers: the depth-0 callers (plan-feature, quick-fix, fast-lane-ship, finalize-feature, the /commit route commit.js and build-feature's phase loop), the commit agent (message authoring, own-context mechanical fix, relaying the answer and the handoff) and the shared commit step commit_changes.py (staging, checks with re-runs bounded by max_automated_fix_retries, branch refusal, the one answer). The step alone writes to git; the checks, the index-lock guard, the answer contract and remedy_handoff.py are components it uses. The shared COMMIT-ANSWER block is drawn with no consumer: no route carries it on main and ADR-086 §7.1 freezes new adoptions; fast-lane-ship and quick-fix are to reach the step from their tier-3 graph commit node (ADR-086 §7.3)."
type: architecture
flight_level: L3-Component
diagram_type: component
status: draft
root: true
created: 2026-12-22
last_updated: 2026-12-23
source_ticket: null
components:
  - build_orchestration
  - git_vcs_operations
  - documentation_system
related_docs:
  - docs/architecture/components/build-orchestration.md
  - docs/reference/shared-commit-step.md
  - docs/reference/remedy-declarations.md
  - docs/architecture/diagrams/c3-037-shared-block-install-and-identity-check-components.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500a-5-ix.yaml
related_code:
  - templates/scripts/commit_changes.py
  - templates/scripts/commit_step_base.py
  - templates/scripts/commit_guardian/remedy_handoff.py
  - templates/scripts/commit_guardian/_remedy_declarations.py
  - config/commit_step.json
  - templates/agents/commit.md
  - templates/workflows-js/_shared/commit-answer.js
  - templates/workflows-js/plan-feature.js
  - templates/workflows-js/quick-fix.js
  - templates/workflows-js/fast-lane-ship.js
  - templates/workflows-js/finalize-feature.js
  - templates/workflows-js/commit.js
  - templates/workflows-js/build-feature.js
tags:
  - shared-commit-step
  - commit-agent
  - commit-answer
  - BO-4500a-5-ix
---

# Shared Commit Step — Callers and the Commit Agent's Role — Component Diagram

After the BO-4500a migration there is one place where a commit is made: the shared commit step
`commit_changes.py`. Every route reaches it the same way. The route dispatches the commit agent,
the agent calls the step, and the step answers with one JSON object. This diagram shows who does
what in that chain and which components the step leans on.

```mermaid
C4Component
    title Shared commit step - callers, commit agent and step after the BO-4500a migration

    Container_Boundary(callers, "Depth-0 callers - engage a specialist on a handoff, then re-offer") {
        Component(r_plan, "plan-feature.js", "route workflow", "commitStageOutput: one supervised call per authoring stage")
        Component(r_qf, "quick-fix.js", "route workflow; tier-3 graph planned (ADR-086)", "Commit phase and changelog commit; the step is to be reached from the tier-3 graph's commit node")
        Component(r_fl, "fast-lane-ship.js", "route workflow; tier-3 graph planned (ADR-086)", "fastlane-commit after the gates and the review; the step is to be reached from the tier-3 graph's commit node")
        Component(r_fin, "finalize-feature.js", "route workflow", "step-3.5-closure-commit of the closed records")
        Component(r_cmt, "commit.js (/commit)", "route workflow, BO-3800a", "Interactive commit; engages the specialist at most once")
        Component(r_bf, "build-feature.js phase loop", "the drive's phase dispatch", "commit phase; BO-3800b handoff routing, MAX_SPECIALIST_ENGAGEMENTS 1")
        Component(ca_block, "COMMIT-ANSWER block - no consumer", "_shared/commit-answer.js; new adoptions frozen, ADR-086 §7.1", "decideCommitAnswer: continue / retry / engage / stop / report. No route on main carries it")
    }

    Container_Boundary(agent_layer, "Commit agent - depth 1, dispatches nobody") {
        Component(agent, "commit agent", "templates/agents/commit.md", "Authors the message when none is given; own-context mechanical fix with precommit-autofix, then a fresh call; relays commit_answer and the handoff unchanged")
    }

    Container_Boundary(step_layer, "Shared commit step") {
        Component(step, "commit_changes.py", "templates/scripts/commit_changes.py", "Staging by name in a private index; checks with re-runs bounded by max_automated_fix_retries; branch refusal; the one answer with remedy / handoff")
        ComponentDb(contract, "config/commit_step.json", "answer contract", "answer_keys, reason_codes families, max_automated_fix_retries, max_transient_retries")
        Component(checks, "Project checks", "repository hook chain, run by git commit", "Fixing checks rewrite a carried file; judging checks fail")
        Component(guard, "Commit serialisation guard", "commit_step_base.lock_refusal, _refuse_held_index", "A held shared index lock is refused as step_index_locked")
        Component(remedy, "remedy_handoff.py + _remedy_declarations", "templates/scripts/commit_guardian/", "Builds the handoff from a check's engage-specialist declaration")
    }

    System_Ext(git, "git - version control", "Written only by commit_changes.py")
    System_Ext(specialist, "Specialist - handoff_target", "e.g. restructuring-specialist with complexity-reduction")

    Rel(r_plan, agent, "dispatches with a path list")
    Rel(r_qf, agent, "dispatches with a path list")
    Rel(r_fl, agent, "dispatches with a path list")
    Rel(r_fin, agent, "dispatches with a path list")
    Rel(r_cmt, agent, "dispatches with the user's arguments")
    Rel(r_bf, agent, "dispatches the commit phase")
    Rel(r_cmt, specialist, "engage-specialist handoff: engages once, then re-offers")
    Rel(r_bf, specialist, "engage-specialist handoff: engages once, then re-offers")
    Rel(agent, step, "one call per attempt; reads the one JSON answer")
    Rel(step, contract, "reads at start")
    Rel(step, guard, "before staging")
    Rel(step, checks, "runs through git commit")
    Rel(step, remedy, "on a failed check")
    Rel(step, git, "commits HEAD plus the named files")
```

Parent: [Build Orchestration — Epic & Ticket Dispatch Sequencing](../components/build-orchestration.md)

See also: [Shared Blocks — Install-Time Fill and Identity Check](c3-037-shared-block-install-and-identity-check-components.md)
(how a shared block such as COMMIT-ANSWER is filled into routes at install; not redrawn here),
[Shared Commit Step — A Route Commits](c3-044-shared-commit-step-route-commits-sequence.md)
(one commit from dispatch to answer) and the
[Shared Commit Step reference](../../reference/shared-commit-step.md) (inputs, answer keys,
reason codes).

## The three layers

| Layer | Component | Does | Does not |
|---|---|---|---|
| Shared step | `commit_changes.py` | Stages exactly the named files (plus a named AC record's edited parent) in a private index seeded from `HEAD`. Runs the project's checks through `git commit`; when a fixing check rewrites a carried file it takes the rewrite in and runs the checks again. Refuses a protected branch (`main`, `master`, origin's default) or a detached checkout before staging. Prints one JSON answer, with `remedy` and `handoff` when the failing check declares a specialist. | Spawn or engage anyone. Retry a `step_*` failure. Skip a check. |
| Commit agent | `commit` (`templates/agents/commit.md`) | Authors a message file when the caller gave none. On `hook_failed` it judges the remedy: an own-context mechanical fix (the `precommit-autofix` skill) followed by a fresh call of the step, or a relayed handoff. Relays `commit_answer` exactly as printed, and copies the handoff keys to the top of its envelope. | Stage, record, reset or stash by hand. Dispatch an agent (it runs at depth 1, ADR-019). |
| Depth-0 callers | the five route workflows, `commit.js` and build-feature's phase loop | Dispatch the commit agent. Decide on the envelope's `commit_answer`. On an `engage-specialist` handoff, engage the named specialist at most once, then re-offer the identical path list and message file. | Write to git themselves. |

**The COMMIT-ANSWER block has no consumer.** `_shared/commit-answer.js` holds one reading of the
envelope (`decideCommitAnswer`): `continue` on committed, `retry` on a `step_` refusal up to
`max_transient_retries`, `engage` on a usable engage-specialist handoff, `stop` on a `policy_`
refusal, `report` otherwise. No route template on main carries its marker pair, and ADR-086 §7.1
freezes new adoptions of it, so it is drawn without connections. Each route reads the envelope
with its own code: plan-feature.js and finalize-feature.js accept only `committed`
(finalize-feature retries a `step_` refusal up to three times), `commit.js` runs its own
engage-once loop, and build-feature's phase loop keeps its handoff routing (BO-3000a, BO-3800b)
with `MAX_SPECIALIST_ENGAGEMENTS = 1`. fast-lane-ship and quick-fix are not to adopt the block:
ADR-086 §7.3 moves their commit criteria (BO-4500a-5-i, BO-4500a-5-iii) to the commit node of
their tier-3 graphs.

**No route writes to git.** The only connection to version control in this diagram is the
step's. The commit agent may read the repository to prepare a message. It never stages or
records anything.

## Built names win; differences noted

Where the BO-4500a-5-ix wording and the built code differ, the diagram uses the built names:

| Criteria wording | As built |
|---|---|
| the commit serialisation guard | BO-1600a-1's cross-process guard is not built (BO-1600a-1 and BO-4500a-4-ii are `todo`). What the step has today is the shared index lock check: `_refuse_held_index` before staging and `commit_step_base.lock_refusal` on a check run's output. Both answer `refused` / `step_index_locked`. The commit itself is built in a private index, so other callers' staged work is never read or reset. |
| remedy_handoff.py / the remedy-declaration loader | `templates/scripts/commit_guardian/remedy_handoff.py`, which reads declarations through `_remedy_declarations.load`. The step runs it with the failing check's hook id and its output. |
| the /commit route | `templates/workflows-js/commit.js`, on main, drawn as the sixth route. |
| the project's checks | The repository's commit hooks, run by `git commit` against the private index. The step drops `SKIP` and an environment-injected `core.hooksPath`. |

## Not yet true on main

State of origin/main at `0a0cdf5b1` (2026-12-22). The diagram draws the topology the migration
completes. These connections are not built yet:

| Connection | State on main |
|---|---|
| fast-lane-ship → commit agent → step | Planned, ADR-086 tier 3: the step is to be reached from the commit node of the tier-3 fast-lane graph, not through COMMIT-ANSWER in `fast-lane-ship.js` (ADR-086 §7.3). BO-4500a-5-i is held at readiness `reviewed` until that node exists. Today the route dispatches the commit agent, but its prompt still says to stage every change (add all), commit directly, and retry once on a failed hook, and it reads `status` from its own schema, not `commit_answer`. |
| quick-fix → commit agent → step | Planned, ADR-086 tier 3: the step is to be reached from the commit node of the tier-3 quick-fix graph, not through COMMIT-ANSWER in `quick-fix.js` (ADR-086 §7.3). BO-4500a-5-iii is held at readiness `reviewed` until that node exists. Today the route dispatches the commit agent to stage and commit named files, and reads its own `COMMIT_SCHEMA` reply, not `commit_answer`. |
| commit.js prompt | It still asks the agent to run `remedy_handoff.py` itself on a refusal. The agent template now relays the handoff the step built. |
| step → commit serialisation guard | The BO-1600a-1 guard does not exist. Only the index lock check above is built. |

## Legend and notes

**Boundaries** are the three layers. **External systems** are git and the specialist a handoff
names. `config/commit_step.json` is drawn as a store: the step reads its answer keys, reason-code
families and retry ceilings at start and refuses (`step_config_unreadable`) without it.
