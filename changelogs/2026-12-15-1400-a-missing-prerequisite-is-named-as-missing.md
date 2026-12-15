---
title: "A prerequisite that names no ticket is reported as unresolved, and build-ticket checks prerequisites too"
date: "2026-12-15"
time: "14:00"
type: manual
components:
  - build_orchestration
  - supervisor_system
summary: "Builds BO-100e-1-ii. Finding a bare-sibling depends_on entry already worked on main (BO-3900e). Two gaps remained. First, /build-feature reported a depends_on entry that names no file as not_in_run_set, the same word it uses for work that is just not scheduled yet, so a typo looked like waiting work. It now reports unresolved_reference, and the ticket is still withheld. Second, build-ticket.js had no prerequisite check at all and drove a ticket that /build-feature would withhold. It now reads depends_on from its planner and runs a new shared PREREQUISITE-GATE block before any phase agent. The block releases only prerequisites whose own record reads status: done and uses the same state names as build-feature.js."
description: "templates/workflows-js/build-feature.js: the per-ticket release gate keeps each resolveDependsOnPath result. An entry that resolved to no file is reported as `unresolved_reference` instead of `not_in_run_set`, and it is still withheld. The gate's if/else chain is rewritten as one expression with the same order and outcomes; the long comment is kept in shorter form. templates/workflows-js/build-ticket.js: PLANNER_SCHEMA and the planner prompt gain `depends_on`, verbatim and omitted when absent. After the planner, an empty PREREQUISITE-GATE marker pair and a call to prerequisiteGate(). A withheld ticket returns status blocked, classification withheld, with withheld_by, prerequisite_states and unresolved_references, and no phase agent is spawned. To meet the file-size ratchet (build-ticket.js was 1101 measured lines against a 1000 limit; it is now 1091), the restructuring specialist removed the second BO-1900a-4-i worktree check before Phase Dispatch: it repeated the guard right after workspaceEnsure on the same value with no reassignment in between, so it could not fire; that earlier guard and its worktree-undetermined payload are unchanged. templates/workflows-js/_shared/prerequisite-gate.js (new) holds that gate. It is self-contained and resolves an entry where resolveDependsOnPath does: beside the ticket, then done/, then the parent when the ticket is in done/; a tickets/ entry against the worktree root; an absolute entry as written. _shared/README.md lists the block. unit_tests/prompt_assembly/harness_build_ticket_guard.mjs: the ticket-planner stub reports the on-disk record's depends_on when it names one. AC store: BO-100e-1-ii is added, work_status done, covered by unit_tests/prompt_assembly/test_bo_100e_1_ii.py (6 covers-tagged tests, including a seam test that both drivers release a dependant whose prerequisite is done). BO-100e-1 covered_by gains BO-100e-1-ii and stays done."
commits:
breaking: false
---

## Entry

When a ticket says it depends on another ticket that doesn't exist, perhaps because of a
typo, the build now says so plainly: the prerequisite is "unresolved". Before, it said the
same thing it says about work that simply hasn't been scheduled yet, so you went looking
for a scheduling problem that wasn't there. The ticket is still held back either way.

Building a single ticket on its own now checks its prerequisites first, the same way
building a whole epic does. A ticket whose prerequisites aren't done, or can't be found, is
held back before any work starts, and you are told which prerequisite stopped it.
