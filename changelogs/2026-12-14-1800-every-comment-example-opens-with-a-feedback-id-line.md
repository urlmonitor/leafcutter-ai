---
title: "Every Comments-entry example an agent copies opens with a feedback-id line"
date: "2026-12-14"
time: "18:00"
type: manual
components:
  - build_orchestration
  - supervisor_system
summary: "Several sign-off and note examples in the agent templates and skills had no feedback-id line directly under their heading, so an agent that copied one wrote an entry the commit-time check-feedback-id hook refuses. Every phase sign-off example now opens with a documented real-id placeholder, every note entry opens with feedback-id: (not-a-signoff), and the signoff skill defines the placeholder list, the heading-schema-illustration mark and the note value once each. A template lint and a real-hook proof keep the examples correct."
description: "BO-2000g-1, -2, -2-i, -3, -3-i, -3-ii, -4, -4-i (done). Templates: signoff skill (new §3a Real-id placeholder spellings, §3b Heading-schema-illustration mark, §3c Note entries (not-a-signoff); §6 examples), python-coder, test-writer, status-checker, commit, ticket-supervisor, live-surface-tester (skipped-run heading now status ok), building-epics and ticket-authoring skills. Tests unit_tests/prompt_assembly/test_bo_2000g_*.py and unit_tests/feedback/test_bo_2000g_2_i.py."
commits:
breaking: false
---

## Entry

The examples that show an agent how to write its comment in a ticket now all start with the
line the commit check looks for. A finished-phase example tells the agent where to put the id
its feedback step printed; a plain note, such as an audit line or a warning, carries a fixed
marker instead. The sign-off guide defines the allowed spellings and the note marker in one
place each, and the three example headings that only illustrate the format are marked so they
are not mistaken for entries to copy. A test now walks every template and checks each example,
and another commits each one through the real commit check.
