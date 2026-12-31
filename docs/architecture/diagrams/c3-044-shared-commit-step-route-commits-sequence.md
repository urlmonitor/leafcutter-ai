---
title: "Shared Commit Step — A Route Commits — Sequence Diagram"
description: "L3 sequence diagram of one commit after the BO-4500a migration: the route dispatches the commit agent, the agent authors a message when none was given and calls commit_changes.py, the step refuses a protected or missing branch, runs the project's checks, takes in a fixing check's rewrite of a named file and re-runs the checks in a loop bounded by max_automated_fix_retries, ending in a pass or in hook_failed / check_unsettled, and its one answer returns to the route. Each of the four answers is shown with what the route does, every non-committed answer carries its reason_code family, and hook_failed returns to the commit agent first: mechanical-autofix is fixed in the agent's own context before a fresh call, engage-specialist continues to the depth-0 caller, which engages the specialist at most once and re-offers the identical commit."
type: architecture
flight_level: L3-Component
diagram_type: sequence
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
  - docs/architecture/agent_delivery_workflows.md
  - docs/reference/shared-commit-step.md
  - docs/reference/remedy-declarations.md
  - docs/architecture/diagrams/c3-043-shared-commit-step-callers-and-commit-agent-components.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500a-5-x.yaml
related_code:
  - templates/scripts/commit_changes.py
  - templates/scripts/commit_step_base.py
  - templates/scripts/commit_guardian/remedy_handoff.py
  - config/commit_step.json
  - templates/agents/commit.md
  - templates/workflows-js/commit.js
  - templates/workflows-js/finalize-feature.js
  - templates/workflows-js/build-feature.js
tags:
  - shared-commit-step
  - commit-agent
  - BO-4500a-5-x
---

# Shared Commit Step — A Route Commits — Sequence Diagram

One commit, from the route that wants it to the answer the route acts on. The route is any
depth-0 caller: a route workflow, build-feature's phase loop or `/commit` (`commit.js`). The
commit agent runs at depth 1 and dispatches nobody. The step, `commit_changes.py`, is the only
party that writes to git.

```mermaid
sequenceDiagram
    autonumber
    participant R as Route (depth-0 caller)
    participant A as commit agent (commit.md, depth 1)
    participant S as commit_changes.py (shared step)
    participant K as Project checks (git commit hook chain)
    participant H as remedy_handoff.py
    participant X as Specialist (handoff_target)

    R->>A: dispatch - explicit path list, optional message file, worktree_path, run id
    opt no message file was given
        A->>A: author a message file following the project's commit-message rules
    end
    A->>S: commit_changes.py --workspace W --message-file F --supervised --run ID PATH ...
    Note over S: reads config/commit_step.json, checks the message file
    Note over S: refuse_protected_branch - before any staging or check
    S-->>A: refused [policy_] policy_protected_branch, policy_detached_head
    Note over S: _refuse_held_index, then validate_paths
    S-->>A: refused [step_] step_index_locked
    S-->>A: refused [policy_] policy_path_not_a_file, policy_path_not_found, policy_path_outside_workspace
    Note over S: stage HEAD plus the named files in a private index
    S-->>A: nothing_to_commit [nothing_] nothing_changed
    S->>K: run 1 of the checks
    K-->>S: a fixing check changed a named file, src/app.py
    loop while a fixing check rewrote a carried file, at most max_automated_fix_retries re-runs (config/commit_step.json, 3)
        Note over S: take the rewrite into the private index, record it in autofixed
        S->>K: re-run the checks
    end
    alt a run passes
        K-->>S: passed, the commit is recorded
        S-->>A: committed - sha, paths, autofixed
    else a fixing check still rewrites on the last allowed re-run - no further run
        K-->>S: a carried file was rewritten again
        S-->>A: hook_failed [check_] check_unsettled
    else a judging check fails
        K-->>S: failed, with its output
        S->>H: --hook-id of the failing check, its output on stdin
        H-->>S: handoff payload, only for an engage-specialist declaration
        S-->>A: hook_failed [check_] check_failed
    end

    Note over R,A: The agent relays commit_answer exactly as printed, in the envelope status / commit_answer / earlier_answers
    alt committed
        A-->>R: envelope ok
        R->>R: record sha, read unlisted_changes, continue
    else nothing_to_commit
        A-->>R: envelope blocker
        R->>R: report - never a success where work was expected
    else refused, policy_ family
        A-->>R: envelope blocker
        R->>R: stop - the request must change, never retried unchanged
    else refused, step_ family
        A-->>R: envelope blocker
        R->>A: may re-offer the identical call, up to max_transient_retries (3), then report
    else hook_failed, check_ family - back to the commit agent for autofix judgement
        Note over A: remedy.disposition decides
        alt mechanical-autofix
            A->>A: precommit-autofix in its own context, fixes the named file
            A->>S: fresh call - identical path list and message file, at most max_automated_fix_retries calls
        else engage-specialist - the agent cannot spawn at depth 1
            A-->>R: envelope handoff - handoff_target and remedy copied to the top level
            R->>X: engage at most once - remedy.skills and remedy.demand
            X-->>R: ok
            R->>A: re-offer the identical commit
            A->>S: fresh call - identical path list and message file
        else author-clears, or remedy is null
            A-->>R: envelope blocker - reported; the author clears hook_output
        end
    end
```

Parent: [Agent Code Delivery Workflows](../agent_delivery_workflows.md)

See also: [Shared Commit Step — Callers and the Commit Agent's Role](c3-043-shared-commit-step-callers-and-commit-agent-components.md)
(the components in this flow) and the
[Shared Commit Step reference](../../reference/shared-commit-step.md) (inputs, answer keys,
reason codes, the remedy and handoff payload).

## How answers are written

Every answer the step returns is one dashed arrow from the step to the commit agent. A
non-committed answer names its status, then its `reason_code` family in brackets, then the codes
from `config/commit_step.json` that can end the call at that point:

```text
S-->>A: <status> [<family>_] <code>, <code>
```

| Family | Status | What the route does |
|---|---|---|
| `policy_` | `refused` | Stop. The request must change; retrying it unchanged cannot succeed. |
| `step_` | `refused` | The step could not finish. The route may re-offer the identical call up to `max_transient_retries` (default 3), then reports. The step itself never retries. |
| `check_` | `hook_failed` | Back to the commit agent, which acts on `remedy.disposition`: mechanical-autofix, engage-specialist or author-clears. |
| `nothing_` | `nothing_to_commit` | Report. `nothing_changed` is never read as success where work was expected. |

A `committed` answer carries no reason code. The route records `sha` and continues.

## Reading the flow

**Order of one call.** The step refuses a protected branch (`main`, `master`, origin's
recorded default) or a detached checkout before anything is staged. It then refuses a held
shared index lock and any path that is not an explicit file in the workspace. It stages
`HEAD` plus the named files in a private index, answers `nothing_to_commit` when none of them
changed, and only then runs the checks.

**Bounded re-runs of the checks.** In this trace a fixing check rewrites `src/app.py` on the
first run. The step takes the rewrite in and runs the checks again, and keeps doing so while a
fixing check rewrites a carried file, up to `max_automated_fix_retries` re-runs
(`config/commit_step.json`; the ceiling is read once, before the first run). The loop ends in
one of three ways: a run passes and the commit is recorded; a fixing check still rewrites on the
last allowed re-run, and the call ends `hook_failed` / `check_unsettled` with no further run; or
a judging check fails, which is reported at once as `check_failed` and never re-run. The commit
agent does not run the checks itself. A fresh call of the step is the only way they run again.

**hook_failed goes to the commit agent first.** The agent reads `remedy.disposition`:

- *mechanical-autofix*: the agent applies the `precommit-autofix` skill in its own context and
  makes a fresh call with the identical list and message file. All calls in one dispatch,
  counting the first, are capped at `max_automated_fix_retries`.
- *engage-specialist*: the agent cannot dispatch anyone at depth 1 (ADR-019). It relays the
  handoff that `remedy_handoff.py` built. The depth-0 caller engages the named specialist at
  most once, then re-offers the identical commit, which is a fresh call of the step. If the
  refusal still stands, the caller reports it. The commit is never forced.
- *author-clears*, or no remedy: the agent returns a blocker with the answer.

## Built names win; differences noted

| Criteria wording | As built |
|---|---|
| the mechanical-autofix branch | Drawn as `templates/agents/commit.md` Step 5 describes it. As built, the step fills `remedy` only when the failing check declares `engage-specialist`, because `remedy_handoff.py` builds no payload for any other disposition. A check declared `mechanical-autofix` therefore reaches the agent with `remedy: null` and takes the author-clears branch. Until the answer carries the other dispositions, the mechanical-autofix branch is not reachable from a real answer. |
| "the step refusing on a protected or missing branch" | `refuse_protected_branch` in `commit_step_base.py`: `policy_protected_branch` (`main`, `master`, origin's recorded default) and `policy_detached_head` (no branch). |
| what the route does on each answer | Each route decides with its own code. No route on main carries the shared COMMIT-ANSWER block, and ADR-086 §7.1 freezes new adoptions of it. The route actions drawn are the caller rules of the [Shared Commit Step reference](../../reference/shared-commit-step.md). On a `step_` refusal, `finalize-feature.js` step 3.5 makes up to three attempts with its own loop; plan-feature.js accepts only `committed`. On an engage-specialist handoff, `commit.js` and build-feature's phase loop engage at most once and re-offer. fast-lane-ship and quick-fix are to reach the step from the commit node of their tier-3 graphs (ADR-086 §7.3). |
