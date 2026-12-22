---
title: "Feedback, telemetry and the inline work guard work from a copied install"
date: "2026-12-15"
time: "16:00"
type: manual
components:
  - feedback_collector
  - agent_telemetry
summary: "submit_feedback.py, emit_event.py and the inline work guard now find their install's sink declaration when they run from a copy (as in every workspace made by the workspace maker), instead of refusing or dropping every record. Resolves KI-FC-20261215 (INF-500d-4-xiii)."
description: "templates/scripts/feedback/feedback_sink.py gains is_copy, installs_under, config_dir_for and an ambiguity refusal; submit_feedback.py, templates/skills/agent-telemetry/scripts/emit_event.py and templates/hooks/inline_work_guard.py use them (the last two inline, standard library only). A script counts as a copy only when no link lies between the project root and the script, its top-level directory has no config/, and the project root is not itself an output root. Only a copy looks for a declaration elsewhere under the project: exactly one regular-file candidate wins, none or several keep today's refusal or warning. Linked layouts and runs from the install resolve exactly as before. New AC INF-500d-4-xiii with tests in unit_tests/feedback/test_inf_500d_4_xiii_copied_install.py; the KI moves to resolved."
commits:
breaking: false
---

## Entry

Phase agents working in a package workspace lost every feedback record, every telemetry event
and every inline-work-guard audit line. Workspaces hold copies of these scripts rather than
links, and the scripts found their settings by assuming they had been reached through a link.

They now notice when they run from a copy and look for their install's settings next to it.
If exactly one install is found, they use it. If none or several are found, they refuse or warn
as before and write nothing into the workspace. Scripts reached through a link, or run from the
install itself, behave exactly as before, even when their own settings are missing.
