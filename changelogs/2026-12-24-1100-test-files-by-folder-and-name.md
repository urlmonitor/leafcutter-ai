---
title: "The before-commit test check no longer takes production modules for tests"
date: "2026-12-24"
time: "11:00"
type: manual
components:
  - build_orchestration
  - testing_quality
summary: "A test_*.py file counts as a test only when it also lies in a test folder, so a change to scripts/ac_store/test_enforcement.py no longer stops the work."
description: "TQ-500g-3-viii. The wrong-version gate and its sweep check decided by folder or name. For test_* and *_test.py names the folder must now fit as well."
breaking: false
---

## Entry

The check before a commit asks for an entry for every edited test. It took any file named
`test_*.py` for a test, also the production module `scripts/ac_store/test_enforcement.py`, and
stopped work that no entry could truthfully describe. Such a name now counts only in a test folder
(`tests/`, `unit_tests/`, `integration_tests/` and the like) or at the top of the repository.

A Python test beside its code in a folder without a test name no longer counts as a test here.
