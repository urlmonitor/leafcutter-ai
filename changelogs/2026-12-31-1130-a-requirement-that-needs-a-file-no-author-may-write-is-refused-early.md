---
title: "A requirement that needs a file no author may write is refused before a build is paid for"
date: "2026-12-31"
time: "11:30"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Planning and the start of a build run refuse a requirement that asks for a file neither its test writer nor its coder may write, and the test writer is told the rules its tests are checked against."
description: "DK-900d-1-vi, DK-900b-1-xvii and DK-900b-2-xi. Files modified: kernel/standalone_agent/families/build_demands.py (new), planning/records.py, planning/design.py, planning/enrich_answer.py, planning/design_fields/answer.py, build_authors.py, kernel/graphs/build_run/preflight.py, templates/agents/test-writer.md, docs/agents/coding/test-writer.md and the two install lists."
breaking: false
---

## Entry

Two build runs of one requirement stopped after paid model calls: its test design asked for an `__init__.py` and a `conftest.py`, which the test writer may not write, and its new code lay in a folder ending in `_tests`, which the coder may not touch. Four runs wrote their first tests twice, because the guide called a failing import a valid red and the red check refuses it.

- Planning refuses such a design or file list with the file and the way out named; the step is asked once more with that message.
- The start of a build run refuses it with the code `files_not_writable`, before any model call. A person can still add the helper file first: a file that exists is never refused.
- The test writer is told that it may write only new `test_*.py` files in the designed folders.
- The guide shows how to test a module that does not exist yet: assert that its file is there, then import it inside the test. The red check itself is unchanged.

The wording of a test design is read for its usual forms only. A wish for a helper file that is worded otherwise is refused at the proposal, as before.
