---
title: "Entity recognition: the configured time budget is capped at 30 seconds"
date: "2026-12-21"
time: "09:00"
type: manual
components:
  - decision_kernel
summary: "The entity-recognition time budget (entity_context.max_seconds) now defaults to 30 seconds and refuses any configured value above 30. Before, the 2-second default cut recognition off on real repositories, so the entity index was effectively unusable."
description: "config_entity.py (Field gt=0, le=30), the default config JSON (max_seconds 30.0) and its schema (maximum 30). Tests: test_recognition_budget.py (new), test_recognition.py, test_observability.py now reads the budget from config. DK-300b-3 and DK-300b-3-i records updated."
commits:
breaking: false
---

## Entry

Entity recognition gets up to 30 seconds by default instead of 2. A config value above 30 seconds,
or zero or below, is refused when the config loads.
