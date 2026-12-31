---
title: "Routing a Build Set to Its Declared Crafts — Sequence Diagram"
description: "L3 sequence diagram of how a fast-lane build set is routed to the crafts its members declare, as built: the caller resolves the connected set, the producibility verdict reads the roster and the agent registry, and the dispatch plan hands each member to its declared craft (or the roster default) through a dispatcher the caller supplies, returning a per-member account. Shows where a run refuses before any dispatch: an unresolvable_craft declaration and a capability_gap. The caller today is the fast_lane.py command-line step; the graph route that will call the same step is not yet built."
type: architecture
diagram_type: sequence
flight_level: L3-Component
status: draft
root: true
created: 2026-12-22
last_updated: 2026-12-23
source_ticket: null
components:
  - build_orchestration
  - documentation_system
related_docs:
  - docs/architecture/components/build-orchestration.md
  - docs/architecture/diagrams/c3-fast-lane-build-loop-sequence.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/architecture/adrs/ADR-035-fast-lane-closed-producer-roster.md
  - docs/acceptance-criteria/build-orchestration/BO-3500-buildable-by-any-craft/BO-3500a-5.yaml
related_code:
  - scripts/build_orchestration/fast_lane.py
  - scripts/build_orchestration/_fl_cli.py
  - scripts/build_orchestration/_fl_dispatch_plan.py
  - scripts/build_orchestration/_fl_producibility.py
  - config/fast_lane_roster.json
  - config/agent_registry.json
tags:
  - fast-lane
  - craft-routing
  - producibility
  - BO-3500a-5
---

# Routing a Build Set to Its Declared Crafts — Sequence Diagram

This page shows how the members of one build set are routed to the crafts they declare, and
where a run refuses. It is drawn from `fast_lane.py`, `_fl_producibility.py` and
`_fl_dispatch_plan.py` as they are on main at `018c47b`. A member's craft is its
`assigned_agent`. A member that declares none goes to the roster's `default_producer`. The
crafts a run can dispatch are data in `config/fast_lane_roster.json`, never a list in the code.

> **Who calls this today.** The caller today is the `fast_lane.py` command-line step: the
> `select_connected`, `check_producibility` and `dispatch_plan` subcommands. The graph route
> that will call the same Python step (ADR-086 §2.2, stage A then stage C) is **not yet built**.
> `fast-lane-ship.js` is not drawn as a caller of the dispatch step: it is frozen (ADR-086 §7.1)
> and does not call `dispatch_plan` (see [Notes](#notes)).

```mermaid
sequenceDiagram
    autonumber
    actor C as Caller<br/>today: fast_lane.py command-line step
    participant RES as resolve_connected_build_set<br/>(fast_lane.py)
    participant STORE as AC store<br/>(_build_ac_id_to_path_index, _load_ac)
    participant PV as compute_producibility_verdict<br/>(_fl_producibility.py)
    participant ROS as load_roster<br/>config/fast_lane_roster.json
    participant REG as _registered_agent_ids<br/>config/agent_registry.json
    participant DP as compute_dispatch_plan /<br/>execute_dispatch_plan (_fl_dispatch_plan.py)
    participant D as dispatcher(ac_id, craft, work_tree)<br/>supplied by the caller

    C->>RES: select_connected --ac &lt;id&gt; --ac-root &lt;dir&gt;
    RES->>STORE: read the root's subtree and its unmet depends_on
    STORE-->>RES: records
    RES-->>C: the connected build set, in dependency order

    rect rgba(128, 128, 128, 0.12)
        Note over C,REG: Producibility verdict: check_producibility --ac-ids ... [--roster &lt;json&gt;]
        C->>ROS: load_roster(--roster or the shipped file)
        ROS-->>C: {producers[].id, default_producer}
        C->>PV: compute_producibility_verdict(ac_ids, ac_root, roster)
        PV->>STORE: each member's assigned_agent and test_required
        STORE-->>PV: records
        opt a member's assigned_agent is not on the roster
            PV->>REG: agents[].id (read once, only when needed)
            REG-->>PV: the registered craft names
        end
        alt craft not on the roster and not in the registry
            PV-->>C: producible false, reason_code unresolvable_craft, remedy fix-record
            Note over C,D: Refused before any dispatch: exit 1, dispatch_plan is not run, no craft is dispatched
        else craft registered but not on this run's roster
            PV-->>C: producible false, reason_code capability_gap, remedy add-capability
            Note over C,D: Refused before any dispatch: exit 1, dispatch_plan is not run, no craft is dispatched
        else every member producible
            PV-->>C: {producible: true, unproducible: []}, exit 0
        end
    end

    rect rgba(128, 128, 128, 0.12)
        Note over C,D: Dispatch plan: execute_dispatch_plan(ac_ids, ac_root, roster, dispatcher, work_tree, publish)
        C->>DP: execute_dispatch_plan(...) runs compute_dispatch_plan first
        DP->>STORE: each member's assigned_agent and declared_files
        STORE-->>DP: records
        alt a declared craft is not on the roster
            DP->>REG: is the craft registered? (only when refusing)
            REG-->>DP: registered or not
            DP-->>C: {refused: true, refusal: {ac_id, declared_producer, reason_code, remedy}}
            Note over DP,D: The dispatcher is never called and publish is never called
        end
        loop each member, in dependency order
            alt assigned_agent declared
                DP->>D: dispatcher(ac_id, declared craft, work_tree), source "declared"
            else no assigned_agent
                DP->>D: dispatcher(ac_id, default_producer, work_tree), source "default"
            end
            D-->>DP: returns, then each declared file under work_tree is re-fingerprinted
        end
        opt every artifact_present and a publish callable was given
            DP->>C: publish(account)
        end
        DP-->>C: {refused: false, ok, account: [{ac_id, craft, source, artifacts, artifact_present}]}
    end
```

Parent: [Build Orchestration — Epic & Ticket Dispatch Sequencing](../components/build-orchestration.md)

See also: [Fast-Lane Build Loop — Sequence Diagram](c3-fast-lane-build-loop-sequence.md), the
whole lane around this routing step.

## Walk-through (as implemented)

1. **Resolve.** `select_connected --ac <id>` calls `resolve_connected_build_set`, which
   returns the root's subtree plus its unmet prerequisites, in dependency order. An id that
   is not in the store makes the subcommand exit 1.
2. **Roster.** Each subcommand reads the roster through `load_roster`: the file named by
   `--roster`, else `config/fast_lane_roster.json`. Today that file lists `python-coder` and
   `test-writer`, with `default_producer: python-coder`. The `roster` subcommand prints the
   run's crafts as `{crafts: [...]}` and changes nothing.
3. **Verdict.** `check_producibility` calls `compute_producibility_verdict`. A member is
   unproducible only on an explicit declaration. An `assigned_agent` that is not on the
   roster is looked up in `config/agent_registry.json`. If the name is not registered, the
   entry is `unresolvable_craft` with remedy `fix-record`: the record is wrong. If it is
   registered but this run's roster lacks it, the entry is `capability_gap` with remedy
   `add-capability`. A member with no `assigned_agent` is producible. Any unproducible
   member makes the subcommand print the verdict and exit 1. The caller stops there, so no
   craft is dispatched.
4. **Plan.** `compute_dispatch_plan` maps each member to its craft, in the order given. A
   declared `assigned_agent` is used as written, with `source: "declared"`. A member with
   none gets `default_producer`, with `source: "default"`. The first member whose craft is
   not on the roster ends the plan with the refusal shape, and nothing is dispatched. The
   `dispatch_plan` subcommand prints this plan (`{roster, default_producer, members}`, exit
   0) or the refusal (exit 1).
5. **Dispatch.** `execute_dispatch_plan` computes the same plan, then calls the caller's
   `dispatcher(ac_id, craft, work_tree)` once per member. It fingerprints each of the
   member's `declared_files` before and after the call. `artifact_present` is true only when
   that member's own dispatch created or changed every declared file. A file that merely
   already existed does not count.
6. **Account.** The caller gets `{refused: false, ok, account}`, with one entry per member:
   `ac_id`, `craft`, `source`, `artifacts`, `artifact_present`. `ok` is true only when every
   entry has its artifact. `publish(account)` is called only on a fully successful run.

## Notes

- **The caller today is the command-line step.** The subcommands `select_connected`,
  `check_producibility`, `dispatch_plan` and `roster` in `fast_lane.py` (parser in
  `_fl_cli.py`) are the only production entry points. The graph route that will call the
  same framework-neutral step from a graph node (ADR-086 §4.1, §2.2 stages A and C) is **not
  yet built**.
- **`dispatch_plan` stops at the plan.** No subcommand calls `execute_dispatch_plan`, so no
  command-line run dispatches a craft through this step yet. Today the dispatcher is
  supplied only by the BO-3500a-1 tests (a stub that records each call and writes the
  declared files). A real dispatcher arrives with the graph route.
- **`fast-lane-ship.js` is not a caller of the dispatch step.** It runs `select_connected` and
  `check_producibility` (since BO-2400f-12), but not `dispatch_plan`, and its coder phase
  still dispatches `python-coder` for every member. It is frozen under ADR-086 §7.1 and was
  not changed for BO-3500.
- **The plan's refusal is labelled like the verdict's** (BO-3500a-1-iii). When
  `compute_dispatch_plan` meets an off-roster craft it looks the name up in the agent
  registry: registered gives `capability_gap` / `add-capability`, unknown gives
  `unresolvable_craft` / `fix-record`. The registry is read only on that refusal path.
- **The verdict has two more unproducible cases**, not drawn. A record whose
  `assigned_agent` or `test_required` has the wrong type is `unclassifiable` (remedy
  `fix-record`). A record that declares `test_required: false` is reported with reason code
  `capability_gap`, because this roster proves work only with a passing covering test.
- **Unknown ids.** The verdict skips an id that is not in the store (resolution is the
  resolver's job). The plan gives such an id the default producer.

## Legend

| Element | Meaning |
|---|---|
| Actor | The caller: today the `fast_lane.py` command-line step |
| Participant box | A function or a file the step reads: the resolver, the AC store, the verdict, the roster, the registry, the plan, the dispatcher |
| Numbered solid arrow (`->>`) | A call or a read, in time order |
| Dashed arrow (`-->>`) | A reply, or a result going back |
| `rect` block | One subcommand's or one function's span: the verdict, then the dispatch plan |
| `alt` / `else` block | Outcomes that exclude each other. Only one of them happens |
| `opt` block | A step that happens only when its condition holds |
| `loop` block | Done once for each member, in dependency order |
| `Note over` | A fact about the step, such as where a run ends |

## Cross-Links

- Parent: [Build Orchestration — Epic & Ticket Dispatch Sequencing](../components/build-orchestration.md)
- Sibling: [Fast-Lane Build Loop — Sequence Diagram](c3-fast-lane-build-loop-sequence.md)
- Design of record: [ADR-086 — Moving Every Route onto LangGraph](../adrs/ADR-086-moving-every-route-onto-langgraph.md) (§2.2, §4.1, §7.1) and [ADR-035 — The Fast Lane's Producer Roster Becomes Data, But Stays Closed](../adrs/ADR-035-fast-lane-closed-producer-roster.md)
- Requirement: [BO-3500a-5](../../acceptance-criteria/build-orchestration/BO-3500-buildable-by-any-craft/BO-3500a-5.yaml)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-22 [architecture-diagram-author, BO-3500a-5]: Initial creation.
  The number 041 came from scripts/next_diagram_seq.py 3 on this branch.
  scripts/scaffold/new_arch_doc.py does not exist in this repository, so the
  frontmatter and Legend follow the shape of c3-036. The component page
  build-orchestration.md is itself flight_level L3-Component, and
  check-mermaid-parent-link refuses an L3 parent for an L3 diagram
  (ARCH-LEVEL-ORDER), so this page sets root: true (as c3-034 and c3-036 do),
  links the component page in prose, and is listed in its children: as the
  AC asks. Every participant and message was checked against the code at
  018c47b.
====================================================================
-->
