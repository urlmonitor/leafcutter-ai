---
title: "ADR-086: Moving Every Route onto LangGraph — Order, Parity, Retirement and Paused Runs"
description: "Routes move from the E2 workflow engine to LangGraph one at a time: plan-feature, then finalize, then fast-lane-ship and quick-fix. build-ticket, build-feature and build-epic are not ported: one AC-driven build graph, grown from the fast-lane graph, builds from acceptance criteria with no ticket. Each graph route starts from the hardened copy of the old logic and must pass the old route's known-issue regression tests and one real run before its JS route is removed in its own change. E2-only mechanisms are frozen, and paused JS runs finish under JS or are discarded with notice."
type: "adr"
status: "active"
created: "2026-12-21"
last_updated: "2026-12-28"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - ac_driven_dev
  - finalize
  - decision_kernel
  - git_vcs_operations
related_docs:
  - docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/ADR-078-plan-feature-pause-resume-runtime.md
  - docs/architecture/adrs/ADR-083-standalone-agent-execution-and-context.md
  - docs/architecture/adrs/ADR-030-dual-engine-workflow-support.md
  - docs/architecture/adrs/ADR-070-shell-runner-runs-workflow-shell-commands.md
  - docs/architecture/adrs/ADR-024-interactive-pause-resume.md
  - docs/architecture/adrs/ADR-012-retire-create-ticket-js.md
  - docs/architecture/adrs/ADR-026-ac-driven-build-v2-phased-migration.md
  - docs/architecture/adrs/ADR-035-fast-lane-closed-producer-roster.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500.yaml
  - docs/analysis/2026-09-25-duplication-clusters-that-produce-known-issues.md
  - docs/analysis/standalone-cli-role-generation.md
related_code:
  - templates/workflows-js/plan-feature.js
  - templates/workflows-js/finalize-feature.js
  - templates/workflows-js/fast-lane-ship.js
  - templates/workflows-js/quick-fix.js
  - templates/workflows-js/build-ticket.js
  - templates/workflows-js/build-feature.js
  - templates/workflows-js/build-epic.js
  - templates/workflows-js/commit.js
  - templates/workflows-js/create-ticket.js
  - templates/workflows-js/_shared/README.md
  - templates/scripts/worktree.py
  - templates/scripts/commit_changes.py
  - scripts/ac_store/approve_acs.py
  - scripts/pause_store.py
  - scripts/set_ticket_status.py
  - scripts/ticket_prioritizer.py
  - scripts/build_orchestration/_fl_lifecycle.py
  - scripts/build_orchestration/fast_lane.py
  - scripts/build_orchestration/finalize_closable_set.py
---

# ADR-086: Moving Every Route onto LangGraph — Order, Parity, Retirement and Paused Runs

## Status

| Field | Value |
|---|---|
| **Status** | Accepted: BrainCandy confirmed the §2 order (tier 3 does not wait for tier 2) and the §7.4 exception for PR #1509 |
| **Date** | 2026-12-21 (proposed and accepted) |
| **Author** | adr-author, for BrainCandy |
| **Supersedes** | None. Answers [ADR-078](ADR-078-plan-feature-pause-resume-runtime.md) Q4 and widens its scope from plan-feature to every route |

Everything below marked *planned* does not exist at `1397ebd46`. Nothing here claims a graph route runs.

## Context

On 2026-12-21 BrainCandy chose ADR-078 option C and widened it to every route.
[ADR-084](ADR-084-langgraph-is-the-orchestration-runtime.md) sets the runtime: agents are sub-graphs through the
[ADR-083](ADR-083-standalone-agent-execution-and-context.md) runner, and deterministic steps are Python nodes.
[ADR-085](ADR-085-atlas-controls-runs.md) makes Atlas where a person answers. No plan says which route moves
first, what each move needs, or when a JS route can go.

### The routes today (E2 per [ADR-030](ADR-030-dual-engine-workflow-support.md); `wc -l` at `1397ebd46`)

| Route | Lines | LLM roles it dispatches | Person gates |
|---|---|---|---|
| `plan-feature.js` | 3,071 | ac-triage, pt-classifier, mock-data-author, mockup-author, flow-author, product-owner, business-analyst, it-po, test-designer (:2269, :2371, :967-969, :2558-2580) | yes (`resolveGate` :1557, `pauseAtGate` :1664) |
| `finalize-feature.js` | 1,868 | test-failure-triage (:1104) | yes (hand copy of the gate code :277-420, "keep them in sync" :267; person-only closure gate :1266-1284) |
| `fast-lane-ship.js` | 1,967 | test-writer, python-coder, pr-reviewer, test-breaker (:1343, :1430, :1520, :1753) | none (0 gate calls) |
| `quick-fix.js` | 987 | test-writer, python-coder, changelog-agent (:395, :589, :868) | prose confirmation for PR (:898-963) |
| `build-ticket.js` | 2,080 | every `phaseOrder` agent (:255-276), dispatched as `agentType: phaseName` (:1737) | none beyond phase handoffs |
| `build-feature.js` | 3,513 | the same, through an inlined copy of the build-ticket driver (:12, :2163) | none |
| `build-epic.js` | 589 | ticket-supervisor (:15, :444) | none |
| `commit.js` | 91 | commit, then the named specialist once (:1-17) | commit confirmation |
| `create-ticket.js` | 184 | none: retired per [ADR-012](ADR-012-retire-create-ticket-js.md); it only prints the retirement (:79-95) | n/a |

Three facts constrain the order:

- **Only the business analyst runs standalone** ([role generation](../../analysis/standalone-cli-role-generation.md):51).
  That analysis groups the nine planning roles as the first delivery and test-writer plus python-coder as
  the build pair (:21-42). The DK-700 AC tree owns making roles runnable.
- **Five shared steps are missing.** `worktree.py`, `commit_changes.py`, `approve_acs.py`,
  `pause_store.py`, `set_ticket_status.py` and `ticket_prioritizer.py` exist. `open_pr.py`,
  `sync_with_main.py`, `run_tests.py`, one AC-record writer and one `ac_proof` module do not. They are the
  consolidations the [duplication analysis](../../analysis/2026-09-25-duplication-clusters-that-produce-known-issues.md)
  names (C1 :79-82, C6 :169-172, C7 :186-188).
- **Resume defects sit in plan-feature.** Agents rebuild state from git (plan-feature.js:521, :730, :1257).
  Five open high KIs follow: KI-ACD-20261009-resume-reclassifies, -resume-reads-own-drafts-as-orphans,
  KI-ACD-20261104-covered-route-answer-dropped-when-the-resume-re-triages,
  KI-BO-20260928-pause-verify-rejects-an-enveloped-read-back and KI-BO-20261022 (pause not persisted).

**Cost of not deciding.** E2 work keeps landing that a graph route deletes: PR #1509 adds a 271-line
`_shared/pause-store.js`, and `fast-lane-ship.js` cannot grow under the size ratchet (KI-BO-20260930).

## Decision

### 1. Scope

1.1 Five live routes MUST move: plan-feature, finalize-feature, fast-lane-ship, quick-fix and commit.
`create-ticket.js` MUST NOT be migrated. It MUST be deleted in the shared-steps slot (§9), because ADR-012
already retired it.

1.2 build-ticket, build-feature and build-epic MUST NOT be ported as ticket-driven graphs (BrainCandy,
2026-12-21). Their job goes to **one AC-driven build graph** (§2.2) that grows out of the fast-lane-ship
graph. It builds from acceptance criteria directly and reads and writes no ticket. The three JS routes are
retired under §6.3.

1.3 `commit.js` MUST NOT get its own graph. It becomes the commit node (`commit_changes.py`) plus a single
conditional edge to the named specialist sub-graph, at most once, matching its current bound (:13-15).

### 2. Order

Routes cut over in tiers. Prerequisite work for any tier MUST be allowed to start at once and run in
parallel. Only the cutovers are ordered.

| Tier | Route(s) | Cutover waits for | Rationale |
|---|---|---|---|
| 1 | plan-feature | its own prerequisites (§3) | It has the most gates and all five resume/pause KIs. The checkpointer and `interrupt()` remove that whole class. A draft flow exists. |
| 2 | finalize-feature | tier 1 passing a real run | It reuses tier 1's imported person-gate node in place of its hand copy. It has one LLM role, but needs three missing steps. |
| 3 | fast-lane-ship, quick-fix (either order) | tier 1 passing a real run; **not** tier 2 | Their gates are already deterministic (`fast_lane.py verify_red_baseline` / `verify_green_and_coverage`, fast-lane-ship.js:1302-1312; strict pytest, quick-fix.js:405, :453). Their roles are the build pair plus two. |
| 4 | AC-driven build graph, stages B-D (§2.2) | tier 3 cutover of fast-lane-ship | It extends the fast-lane graph, whose single-AC build is stage A. Each stage cuts over separately. |

**Departure from the proposal:** tier 3 does not wait for finalize. fast-lane-ship has no person gate, and
quick-fix needs only the gate node tier 1 proves. **Challenge on record:** by prerequisites alone plan-feature
is the longest chain (8 roles to make runnable). It stays first for the resume-defect value.

2.1 The draft flow `plan-a-feature-langgraph.flow.json` on `origin/ac/plan-feature-langgraph-flow`
(`13592f04b`) was drafted for option B and MUST be adapted to C before it seeds ACs. Its "decision kernel"
`startRun` becomes the standalone graph. The `decideScope` step (agent `Jev`) MUST be dropped in favour of the
ac-triage/pt-classifier routing, because C needs no Jev credential. Human steps answer through the imported
ledger and `check_submission` (`kernel/interaction/submissions.py:215`).

2.2 **The AC-driven build graph.** Its input is one or more AC ids. It MUST resolve the connected build set
(each root's subtree plus unmet prerequisites, in dependency order), as `fast_lane.py` already does for one
root. It MUST pick each AC's producer from its `assigned_agent` within the closed roster of
[ADR-035](ADR-035-fast-lane-closed-producer-roster.md). It MUST refuse, by name, any AC with a deliverable it
cannot produce, never marking it done. It MUST NOT read or write a ticket. It grows in four stages, and each
stage is useful on its own:

| Stage | Adds | Main dependency | Expected effort |
|---|---|---|---|
| A | Today's fast lane as a graph: one root, test-writer → python-coder, its gates, commit, PR | tier 3 | short: deterministic gates exist |
| B | Several roots in one run; independent batches run in parallel workspaces when their `declared_files` are disjoint (build-epic's job) | stage A, the workspace maker | short: mostly deterministic code |
| C | Producers chosen by `assigned_agent` (frontend-coder, sql-coder, …); ADR-035 is accepted, but the lane still hardcodes `python-coder` | each producer runnable through the ADR-083 runner (DK-700) | medium: one role at a time |
| D | Non-code deliverables (docs, diagrams, live-surface and user-surface checks) recorded on the AC | phase_acbuild_2a's per-AC deliverable checklist ([ADR-026](ADR-026-ac-driven-build-v2-phased-migration.md)), not started | long |

Until stage D lands, an AC that needs a deliverable the graph cannot produce is refused by name, and the JS
build routes stay installed for that work.

### 3. Prerequisites per route

"Roles" means roles runnable through the ADR-083 runner (DK-700). Every row also needs ADR-084's graph
process and checkpointer. Rows with gates also need ADR-085's person-answer path.

| Route | Roles (runnable today) | Shared steps it calls (✓ exists / *planned*) |
|---|---|---|
| plan-feature | 9 planning roles (BA only) | ✓ worktree.py, ✓ commit_changes.py, ✓ approve_acs.py (:1984-1990), ✓ requirement_rule_check.py (:1908); *AC-record writer*; *open_pr.py* (PR at :700) |
| finalize | test-failure-triage (none) | ✓ worktree.py, ✓ commit_changes.py, ✓ finalize_closable_set.py (:1233), ✓ set_ticket_status.py (via the closer, :1230); *sync_with_main.py* (step 2, :797-830); *run_tests.py* (:565, :959); *open_pr.py* (:754-767, :1678) |
| fast-lane-ship | test-writer, python-coder, pr-reviewer, test-breaker (none) | ✓ worktree.py, ✓ fast_lane.py gates and `mark_done`, ✓ commit_changes.py (not yet adopted: BO-4500a-5-i todo); *open_pr.py* (:1887-1902) |
| quick-fix | test-writer, python-coder, changelog-agent (none) | ✓ worktree.py, ✓ commit_changes.py (not adopted: BO-4500a-5-iii todo); *run_tests.py*; *open_pr.py* (:903-935) |
| AC-driven build graph (stages B-D) | stage A's roles, then each `assigned_agent` producer stage C admits (none) | everything stage A calls; *run_tests.py*; *ac_proof*; *AC-record writer*. No ticket step: `set_ticket_status.py` and `ticket_prioritizer.py` are not called |

Under C, graph routes MUST NOT call `pause_store.py`. It serves only JS routes until §8 retires them.

### 4. Shared steps: what exists, what is independent

4.1 Each of the five missing steps MUST be one Python script or module, callable from a graph node and from a
CLI. Four are independent of each other and of every route, and MUST be buildable in parallel: `open_pr.py`,
`sync_with_main.py`, `run_tests.py` and the AC-record writer. `ac_proof` depends on `run_tests.py` for its
"every parametrised case passed" check (analysis C1 :79-81). Adopting `ticket_prioritizer.py` needs nothing new.

4.2 [BO-4500](../../acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500.yaml)'s
standing rule (:84-92) MUST apply to each: it starts from the hardened copy, and the regression tests of every
KI it replaces run against the step itself. The AC-record writer starts from
`_fl_lifecycle._update_ac_work_status` (`_fl_lifecycle.py:170`). `run_tests.py` starts from quick-fix's strict
run, with `verify_red_baseline` as the only definition of red. For `open_pr.py` and `sync_with_main.py`, the
AC run MUST name the hardened copy after comparing finalize (:634, :754, :797-830), fast-lane-ship (:1887) and
the CLAUDE.md merge-audit recipe.

4.3 `open_pr.py` and `sync_with_main.py` MUST be authored in the sibling slots BO-4500 already reserves
(BO-4500.yaml:94-102). They MUST NOT be authored a second time under this ADR's L0.

### 5. Parity rule

5.1 A graph route MUST start from the hardened copy of the old route's logic. Where two JS routes carry the
same logic, the one that already has the KI fix is the source.

5.2 Before cutover, every regression test of the old route's known issues, open and resolved, MUST run green
against the graph route. A test that only greps the JS file does not move; a test that runs the graph node
MUST re-prove its behaviour (CLAUDE.md "Verify Behaviorally, Not by Grep").

5.3 The old JS route MUST stay installed until the graph route passes a **real run**: one end-to-end run on a
real request in a maker workspace, gates answered by a person through Atlas, producing the route's real output
(commit, PR or merge), recorded by run id. A scripted or offline run MUST NOT count (ADR-083 §5).

### 6. Retiring a JS route

6.1 After the real run passes, the JS route MUST be removed in its own change, containing only the `.js` file,
tests that exercise only the JS body, `_shared/` blocks left with no consumer, and the entry-point switch. A
behaviour change MUST NOT ride along.

6.2 A `_shared/` block is deleted with its last consumer (`_shared/README.md:7-12`). `workspace-answer.js` goes
last, because seven routes inline it (every live route except `commit.js`; e.g. plan-feature.js:2082,
quick-fix.js:239).

6.3 build-ticket, build-feature and build-epic have no graph successor to pass §5.3, so they retire on a
different test: the AC-driven build graph has built, in a real run, the kinds of AC their remaining work
needs, or nothing open still needs them. A ticket still in flight then either finishes under its JS route
or is rebuilt from its ACs by the build graph. Tickets are not migrated.

### 7. Freeze on E2-only mechanisms

7.1 From this ADR's acceptance, new work MUST NOT go into E2-only mechanisms: the shared JS GATE-ANSWER block
and `plan_run.py` (ADR-078 §2, now permanently dropped), new `_shared/` blocks, new adoptions of existing
blocks (COMMIT-ANSWER, `_shared/awaiting-adoption.json`), or routing more steps through `shell-runner`
([ADR-070](ADR-070-shell-runner-runs-workflow-shell-commands.md)).
Framework-neutral Python steps, agent template fixes and AC/test work stay allowed.

7.2 **Exception: a blocker fix.** Interim E2 work is allowed only when both hold: (a) it fixes an open blocker,
or an open high KI that loses a person's work or makes the route unusable; and (b) the route is still needed
before its graph replacement passes §5.3. Work allowed under the exception MUST NOT give an E2 block a second
consumer.

7.3 BO-4500a-5-i (fast lane) and BO-4500a-5-iii (quick-fix) MUST NOT be built by inlining COMMIT-ANSWER. Their
criteria move to the commit node of the tier-3 graphs.

7.4 **PR #1509** (`fastlane/acd-1300e-3`, merged, +3,282/−782) sends plan-feature's pause-record steps to
`shell-runner` through a new `_shared/pause-store.js`, so §7.1 covers it. It qualifies under §7.2:
KI-BO-20261022 (high) leaves runs unresumable with drafts at risk, and /plan-feature authors every migration
AC (§9) until tier 1 cuts over. Now that it is merged, `pause-store.js` MUST stay plan-feature-only, and
ACD-1300e-3-i..vi are tier-1 parity inputs under §5.2.

### 8. Paused runs (ADR-078 Q4)

8.1 Pause records under `.leafcutter/paused_runs/` (`pause_store.py:45`) MUST NOT be migrated into the
LangGraph checkpointer.

8.2 A run paused under a JS route MUST either finish under that JS route while it is still installed, or be
discarded with a notice. The retirement change (§6) or the install update that delivers it MUST name every
remaining pause record for that route by run id. It MUST state that the record can no longer be resumed. It
MUST NOT delete a record silently. `pause_store.py` MUST be removed with the last JS route that pauses
(finalize or plan-feature, whichever retires later).

### 9. Every step goes through /plan-feature

Each migration step MUST be authored as ACs through `/plan-feature` (ADR-012). This ADR is not the AC tree.
Recommended shape, not authored here:

- **L0 (build_orchestration):** "Every route keeps its place when stopped and resumed, and loses nothing it
  already did well in the move."
- **L1 slots (5):** (a) shared steps: AC-record writer, `ac_proof`, `run_tests.py`, commit node and
  `create-ticket.js` deletion, `depends_on` BO-4500's PR and sync siblings; (b) plan-feature graph;
  (c) finalize graph; (d) AC-driven build graph, stages A-D (§2.2), with the retirement of the three ticket
  build routes (§6.3); (e) quick-fix graph.
  Each route L1 MUST carry §5 as explicit criteria and §8 as its retirement criterion.

## Amendment 1 (2026-12-28): the build run admits producers before stages C and D

Decided by BrainCandy. It applies to the LangGraph build run (`leafcutter run build-feature`) only.
No JS route changes, and the fast lane keeps its own roster.

1.1 The build run MAY admit producers chosen by `assigned_agent` before fast-lane-ship is cut over
(an exception to the tier 4 order in §2 and to stage C in §2.2).

1.2 The producers are one closed list held by the build run: `python-coder`, `frontend-coder`,
`how-to-author`, `reference-author`, and `documentation-expert`, which the run resolves to the
how-to or reference author by the folder of the declared page. A producer is used only once it is
switched on in that list. A requirement naming any other agent, naming none, or naming a producer
that is not switched on MUST be refused by name before anything is claimed or paid for. The run
MUST NOT fall back to `python-coder`. `sql-coder` and prompt producers are not admitted.

1.3 One requirement has one producer. Work that needs code and a page is two requirements and two
runs, the code first.

1.4 A documentation page MAY be built before stage D and without the per-AC deliverable checklist
(phase_acbuild_2a). It needs `test_required: false` with a `test_rationale`, and exactly one declared
page under `docs/how-to/` or `docs/reference/`. Instead of tests, a script reads the run's own change
and checks that the page changed, has content beyond headings and template text, that its relative
links resolve and that a page or requirement a person maintains leads to it (a generated index does
not count). The existing reviewer then judges the change against the criteria.

1.5 This does not finish stage D. The stored proof receipt (BO-3500c-1) is not written, so BO-3500c
stays open. Diagrams, ADRs, prompts and every other non-code deliverable are still refused by name.

## Consequences

### Positive

- The resume/pause KI class goes first, on the route that has it, instead of being patched one at a time.
- Tiers 2-4 prepare in parallel, so shared-step and role ACs can be authored today.
- The freeze stops spending on code that a cutover deletes.
- Tying parity to KI regression tests keeps a graph route from bringing back bugs the JS route outgrew.
- About 6,200 lines of ticket-driven build code (build-ticket, build-feature, build-epic) are retired rather
  than ported, and building no longer needs a ticket.

### Negative

- Two runtimes stay installed for a while, and a fix to a live JS route can be needed twice.
- Tier 1 waits on eight roles becoming runnable, the slowest prerequisite in the plan.
- Tests that only grep JS files must be rewritten as behavioural tests.
- A paused JS run still open at retirement is lost unless the person finishes it first.
- Stage D depends on the per-AC deliverable checklist (phase_acbuild_2a), which has not started. Until it
  lands, the JS build routes stay installed for ACs that need docs, diagrams or live checks.

### Operational

- Until each cutover, the JS route stays canonical, including for authoring this migration's ACs.
- Each route's L1 needs an inventory of its open and resolved KIs before parity can be judged.
- LangGraph becomes an adopter dependency at tier 1 (ADR-078 Q1). ADR-084 owns that question.

## Alternatives

- **Big-bang rewrite of all routes at once.** Rejected. It needs every role runnable and every missing step
  built before anything ships. There is no real-run checkpoint per route, so one defect blocks every
  cutover, and nothing remains installed to fall back to.
- **Port build-ticket, build-feature and build-epic as ticket-driven graphs.** Rejected (BrainCandy,
  2026-12-21). It needs every `phaseOrder` agent (build-ticket.js:255-276) before a first run. It would
  rebuild three drivers around a ticket that the AC store already makes redundant, while the fast lane
  already builds from an AC id.
- **Keep JS routes forever beside graphs.** Rejected. Every shared concern would need two homes, an inlined
  `_shared/` block and a Python node. That repeats the "fixed here, not there" failure the duplication analysis
  traced to 20+ KIs. The size-ratcheted `fast-lane-ship.js` could never change again without a skip.

## References

Frontmatter lists every related ADR and source. §8 winds down the [ADR-024](ADR-024-interactive-pause-resume.md) substrate.

### Open questions

1. **Order.** Resolved 2026-12-21: BrainCandy confirmed §2, including that tier 3 does not wait for tier 2.
2. **PR #1509.** Resolved 2026-12-21: BrainCandy confirmed the §7.4 exception, and the PR is merged.
3. **Roadmap.** Resolved 2026-12-21 (BrainCandy): `phase_acbuild_2b_ticket_demotion` is dropped,
   `phase_acbuild_3_migration` is rewritten as moving consumers onto the graph runtime and retiring the
   ticket build routes, and a new `phase_langgraph_migration` carries tiers 1-4 of §2 as exit criteria.
4. **Pause-record route identity.** Finalize run ids are `finalize-<branch>` (finalize-feature.js:1269). Not
   checked: whether plan-feature's records name their route, which §8.2 needs.
5. **BA adapter.** Resolved 2026-12-21: PR #1517 put the Claude Code adapter on main.
   `kernel/standalone_agent/runner.py:38` sets `SUPPORTED_ROLES = ("business-analyst",)`, so "BA only" is
   checked in code, not in a document.
