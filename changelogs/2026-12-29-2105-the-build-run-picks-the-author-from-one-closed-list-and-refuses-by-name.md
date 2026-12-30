---
title: The build run picks the author from one closed list and refuses by name
date: "2026-12-29"
time: "21:05"
type: manual
components: 
  - build_orchestration
  - decision_kernel
summary: "The build run picks the author from one closed list of producers and refuses other agents by name."
description: "BO-3500e-1. A build run takes the author, the files it may write and the proof owed from one closed list of producers; only python-coder is switched on. An agent off the list, or switched off, is refused by name at the start of a build run and by the standalone test-writer and python-coder admission; none at all is refused at the start of a build run. Files modified: kernel/graphs/build_run/author_steps.py, kernel/graphs/build_run/preflight.py, kernel/standalone_agent/families/build_authors.py, kernel/standalone_agent/families/build_case.py, kernel/standalone_agent/families/build_checks.py, kernel/standalone_agent/families/build_family.py, kernel/standalone_agent/families/profiles.py, the BO-3500e-1 record (one must_catch entry), tests/kernel/integration/build_run/producers/."
breaking: false
---

## Entry

The build run picks the author from one closed list of producers and refuses every other agent by name.

The must_catch entry "the gate always allows" was removed from test_a_file_the_producer_may_not_write_is_refused because that name means the agent gate in the other tests, which this test cannot catch; its own gate is already named by "drop the file-type condition".
