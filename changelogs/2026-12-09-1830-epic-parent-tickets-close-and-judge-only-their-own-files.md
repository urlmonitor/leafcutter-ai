---
title: "An epic's parent tickets can close while their children are still to be built, and each done ticket answers only for its own files"
date: "2026-12-09"
time: "18:30"
type: manual
components:
  - commit_guardian
  - build_orchestration
  - build_pipeline
summary: "Two commit checks halted epic drives at every parent ticket and made each later ticket list its siblings' files. check-ticket-ac-status-parity now accepts a done ticket whose source AC is in_progress only because it is a composite waiting on unfinished covered_by children, judged by the same shared classifier mark_ac_done.py uses; every other mismatch is still refused. check-predone-scope now counts, for a done ticket in an epic folder, the files_touched of every other ticket of that epic, so the ticket only declares its own work; a file no ticket of the epic declares is still refused."
description: "BO-2500b-1-iv (new): templates/scripts/commit_guardian/check_ticket_ac_status_parity.py asks scripts/ac_store/_done_proof_composite.py (_composite_child_ids, _unproven_composite_children) whether an in_progress AC is waiting on unfinished children; test unit_tests/commit_guardian/test_bo_2500b_1_iv_parent_ticket_closes.py. BP-1100e-4 (new): templates/scripts/commit_guardian/hooks/_epic_sibling_scope.py (new) maps a ticket to its epic folder (tickets/00_inbox/epics/EPIC-*/ or tickets/01_todo/EPIC-*/, plus done/) and collects the siblings' files_touched; templates/scripts/commit_guardian/hooks/check_files_touched_reconciliation.py unions them in Pass 1, its multi-line print() calls are joined with identical output, and its stale 'advisory by default' docstring is corrected; test unit_tests/commit_guardian/test_predone_scope_epic_siblings.py."
commits:
breaking: false
---

## Entry

Building an epic whose tickets include parent requirements with child requirements no
longer needs a person to patch ticket records at each step. A parent ticket used to be
refused at the moment its own work was done, because its requirement correctly stays
"in progress" until the child requirements, which are built after it, are finished. That
case is now accepted, and the check says which children it is waiting on. Any other
mismatch between a finished ticket and its requirement is still refused.

On an epic branch, a finished ticket used to be compared with every change on the whole
branch, so each later ticket had to list all its earlier siblings' files as out of scope.
Files that another ticket of the same epic declares now count as accounted for, so a ticket
lists only its own work. A changed file that no ticket of the epic declares is still
refused.
