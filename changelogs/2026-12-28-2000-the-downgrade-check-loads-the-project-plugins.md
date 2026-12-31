---
title: "The check against reopening a requirement runs its tests with the shared layout fixture"
date: "2026-12-28"
time: "20:00"
type: manual
components:
  - testing_quality
summary: "A passing test that needs a plugin fixture was reported as failing, which blocked reopening its requirement; it now counts as passing."
description: "The check emptied pytest's addopts and so also dropped the plugin providing the shared layout fixture. It now re-adds that one listed plugin and ignores PYTEST_ADDOPTS."
breaking: false
---

## Entry

The check that blocks reopening a done requirement while its tests fail ran them without the plugins that `pytest.ini` registers. A test using a fixture from one of them ended with "fixture not found" and was reported as failing, although it passes in a normal run.

- The check now loads the shared reference layout plugin when `pytest.ini` registers it. It is the only entry on a fixed list; every other plugin stays out, so a test that needs one is still reported as failing.
- Nothing else is taken from `addopts`: no test selection, no expected failures for unfinished requirements and no list of known failing tests.
- The check no longer passes `PYTEST_ADDOPTS` on to the tests it runs, so a selection set there cannot leave a failing test out.
