---
title: The test-runner agent card lists the test command setting the agent reads
date: "2026-12-14"
time: "19:00"
type: manual
components: 
  - agent_registry
summary: "docs/agents/cards/test-runner.card.md was regenerated from templates/agents/test-runner.md by build.py's Agent cards phase. Its configuration table now lists testing_context.test_command, which the template has declared since TQ-200d-4-ii; the committed card had not been regenerated since."
description: "Docs only: one table row added to the generated test-runner card. No template or code change."
breaking: false
---

## Entry

The test-runner agent's card now lists the project test command setting, which the agent uses
to run a single named test file. The agent already read this setting; only the published card
was out of date.
