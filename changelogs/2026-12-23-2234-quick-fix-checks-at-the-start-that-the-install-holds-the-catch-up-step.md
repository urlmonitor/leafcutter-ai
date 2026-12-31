---
title: Quick-fix checks at the start that the install holds the catch-up step
date: "2026-12-23"
time: "22:34"
type: manual
components: 
  - build_orchestration
summary: "Quick-fix now notices before any costly step that the install lacks the catch-up scripts, instead of after the fix is committed."
description: "1 commit, bug fix (BO-4500d-6-iv): the quick-fix Guards phase checks that sync_with_main.py and sync_with_main_answer.py are installed, and blocks the run if one is missing."
commits: 
  - "2022e1fa60ec2f0c6f753fe8cb183207e1aa14d2"
breaking: false
---

## Entry

Quick-fix first looked at `sync_with_main.py` in its catch-up phase, after the fix was committed. An
install built before that script existed was only noticed after about two hours (run
`wf_2530c38a-978`).

The Guards phase now lists the install's scripts folder before any costly step. If
`sync_with_main.py` or `sync_with_main_answer.py` is missing, the run is blocked with
`halt_reason` `catch_up_step_missing`, naming the folder, the missing file and the remedy. A reply
that gives no answer is logged and the run goes on. The catch-up phase before the push is unchanged,
and so is which copy of the script runs.

The dispatch-order test in `test_quick_fix_escalation_and_topology.py` gains the new step's label.
The new tests were verified on Linux under `AC_ENFORCE_STRICT=1`: they fail without the
`quick-fix.js` change and pass with it.
