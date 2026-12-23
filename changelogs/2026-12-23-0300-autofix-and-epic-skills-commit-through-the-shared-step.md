---
title: The autofix and epic-building skills commit through the shared step
date: "2026-12-23"
time: "03:00"
type: manual
components:
  - build_orchestration
  - git_vcs_operations
  - skills_system
summary: "precommit-autofix and building-epics no longer carry their own staging and commit recipes; every commit is one call of the shared commit step."
description: "BO-4500a-5-vi. precommit-autofix loses `git add -u` and its own retry: after each fix it makes one fresh call of the shared step, capped by max_automated_fix_retries, and an engage-specialist hook returns the step's handoff to the depth-0 caller. building-epics section 5 no longer names the never-written scripts/epic_lock.py or the .epic-commit-lock recipe; overlapping commits are kept apart by the step's git-write guard (BO-4500a-4-ii), and section 5.6 replaces stage-all-in-scope with one step call naming an explicit path list. Composite BO-4500a-4 closed now that all nine children are done."
breaking: false
---

## Entry

- `templates/skills/precommit-autofix/SKILL.md`: Step 5 is a fresh call of the shared commit step, retried once per fix and capped by `max_automated_fix_retries`; Step 4a.0 returns the step's `handoff` for engage-specialist hooks.
- `templates/skills/building-epics/SKILL.md`: §5 and §5.1-§5.4 describe the step's git-write guard instead of a lock file and a missing helper; §5.6 points at the shared step with an explicit path list.
- New tests: `unit_tests/workflows/test_bo4500a_5_vi_skills_use_shared_step.py`, `unit_tests/build_orchestration/test_bo4500a_5_vi_bo210c2_against_the_step.py`.
- AC BO-4500a-5-vi criteria aligned with the configured retry ceiling (user decision 2026-10-14) and marked done; composite BO-4500a-4 marked done.
