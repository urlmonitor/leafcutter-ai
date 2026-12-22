---
title: "The fast lane leaves a pulled-in parent with unbuilt children at todo and still ships the run"
date: "2026-12-22"
time: "09:30"
type: manual
components:
  - build_orchestration
summary: "Builds BO-2400f-9-ii. A fast-lane run for BO-4500c-2 pulled in the parent BO-4500c-1 as a prerequisite while its four children were still todo. mark_done marked the parent done and the check-done-proof hook then refused the commit. Had the parent stayed todo, the stale-todo guard would have failed the run, so the run could not ship either way. mark_done now applies the hook's own composite rule. A parent whose children are not all done and covered is left at todo and is not reported stale. A parent whose children are all done, counting children marked done in the same step, is still marked done. Leaves are handled as before."
description: "scripts/build_orchestration/_fl_lifecycle.py: new mark_done_leaves_then_composites. It imports _collect_all_covered_ids, _composite_child_ids, _unproven_composite_children and collect_store_ids from scripts/ac_store/_done_proof_composite.py, the module check_done_proof.py uses, so the rule is shared and not copied. Built ids are split into composites (covered_by names an AC-id child) and the rest. The rest go through mark_done_built_acs unchanged. Each composite is then judged against the store on disk, repeating until nothing changes so that a nested composite can unblock its parent. A composite whose children are all done and covered goes through the same coverage-gated mark_done_built_acs. A composite with an unfinished child is released to todo (release_claim) and returned in deferred_composites. One whose children are all retired falls back to its own proof, as in the hook, and is not deferred. scripts/build_orchestration/fast_lane.py: the mark_done subcommand calls the new function and runs check_no_stale_todo over its stale_checked set (the built ids minus the deferred ones). The JSON payload gains the key deferred_composites; marked_done, all_done and stale are unchanged in meaning, and so is the exit code rule. AC store: BO-2400f-9-ii is added (L3 under BO-2400f-9), work_status done, covered by unit_tests/build_orchestration/test_bo2400f_9_ii_pulled_in_parent.py (3 covers-tagged tests that drive fast_lane.main(['mark_done', ...]) against a temporary store and then run check_staged_done_proofs over every record). BO-2400f-9 covered_by gains BO-2400f-9-ii and stays done."
commits:
breaking: false
---

## Entry

The fast lane can now finish a run that had to pull in a parent requirement as a
prerequisite before that parent's own parts were built. The parent stays open (todo) and the
run still succeeds. Before, the run either marked the parent finished, which the commit
check then refused, or left it open, which the run counted as a failure. So the run could not
be shipped at all.

A parent whose parts are all finished, including parts finished in the same run, is still
marked finished. Nothing changes for requirements that have no parts.
