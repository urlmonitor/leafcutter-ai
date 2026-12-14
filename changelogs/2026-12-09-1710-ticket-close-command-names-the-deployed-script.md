---
title: "The command that closes a ticket names the script where the install actually put it"
date: "2026-12-09"
time: "17:10"
type: manual
components:
  - build_orchestration
summary: "The build route's completion write told the closer to run scripts/set_ticket_status.py. That path exists only in the package's own checkout. A project that installs the package has the script at <output_root>/scripts/, so in DIAGraph one closer used the submodule copy and the next refused, and closing a ticket was a guess. Both build drivers now name <work tree>/{{config.output_root}}/scripts/set_ticket_status.py. status-checker and the three skills that prescribe the script name the same location."
description: "BO-400a-2-vii (new): templates/workflows-js/build-feature.js and build-ticket.js writeTicketCompletion; templates/agents/status-checker.md; templates/skills/building-epics, build-single-ticket, finalize-feature-archive-check SKILL.md. Test unit_tests/workflows/test_bo_400a_2_vii.py."
commits:
breaking: false
---

## Entry

When a build finished a ticket, the step that records it as done pointed at a script location
that only the package's own repository has. In a project that installs the package, the closer
had to guess where the script was, and sometimes refused. The step now names the copy that the
install puts inside the work's own folder.
