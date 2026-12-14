---
title: "A file-size demand above the cut-off brings in the restructuring specialist, and the commit step finds a refused check's handoff by its hook id"
date: "2026-11-17"
time: "21:00"
type: manual
components:
  - commit_guardian
  - build_orchestration
  - ac_store
summary: "GE-127f-3 wiring and BO-4500a-4-ix. check-file-size prints FILE_SIZE_REFUSAL_RECORD for demands above 5 measured lines and its declaration names restructuring-specialist (BrainCandy, 2026-11-17); commit_changes.py now hands remedy_handoff.py the failing check's hook id, so a handoff is built at all, check-complexity's included."
description: >-
  check_file_size.py: both refusal printers return the demand when it is handed to the
  specialist; _print_refusals collects them and _print_outcome prints one
  `FILE_SIZE_REFUSAL_RECORD: [{"path", "lines_to_remove"}]` line listing only those. A refusal
  whose demands the author may all clear prints no record, so no handoff is built and the
  step answers hook_failed with remedy null. templates/scripts/precommit-autofix.json:
  check-file-size's engage-specialist declaration names restructuring-specialist (agent and
  subagent_type) with no skills and a new instruction; test_ge_132a_2_validator.py's pinned
  table and GE-132a-2's amended_by record BrainCandy's change. commit_changes.py: new
  _hook_id reads the "- hook id:" line pre-commit prints under the Failed line, and
  _failed_commit passes it to _handoff (display name only as a fallback); the answer's
  hook_name is unchanged. Before, the display name was passed as --hook-id, remedy_handoff.py
  found no gating hook by that name, and no real refusal ever carried a handoff. New L3
  BO-4500a-4-ix under BO-4500a-4. New tests drive the real commit_changes.py through real
  pre-commit with the real hooks and seed declarations:
  unit_tests/build_orchestration/test_bo_4500a_4_ix_handoff_hook_id.py and
  unit_tests/commit_guardian/test_ge_127f_3_handoff.py.
  Existing installs keep their local .claude/precommit-autofix.json, which still names
  python-coder for check-file-size; the build writes that scaffold only when absent.
breaking: false
---

## Entry
