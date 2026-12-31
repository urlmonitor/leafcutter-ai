---
title: "A step stopped at its time limit says so"
date: "2026-12-31"
time: "11:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "When the workspace maker stops a step at its time limit, its message now names the step and the limit and says that trying again on a less busy machine can help."
description: "BO-4300c-2-iii. Files modified: templates/scripts/worktree_answer.py and the maker modules that set a time limit."
breaking: false
---

## Entry

On a busy machine a run could not be continued and only said "The install build failed inside the new workspace". The build had been stopped after its 300 seconds. A fetch stopped after 60 seconds sent the reader to check whether the server was reachable, and a protection check that was stopped read like a protection that does not work.

The message now ends with, for example, "Stopped at a time limit: the install build (limit 300 s). Trying again when the machine is less busy can help." This holds for the install build, the git steps and the hook set-up. Codes, exit codes and time limits are unchanged, and a failure of any other kind keeps its message.
