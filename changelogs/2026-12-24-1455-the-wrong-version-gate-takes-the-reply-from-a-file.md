---
title: "The wrong-version gate takes the prepared reply from a file"
date: "2026-12-24"
time: "14:55"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The finish step accepts a file path for test-breaker's reply, and the list step names a new, empty file for each round."
description: "wrong_version_writer.py list --work-key answers with reply_file, a new empty file under .leafcutter/wrong-version/ that never shows in the change status. wrong_version_gate.py finish --reply takes that path as well as -. TQ-500g-1-xxii."
breaking: false
---

## Entry

Until now, test-breaker's whole reply had to be passed to the finish step on standard input, inside one long command. The finish step now also takes the path of a file. The list step, when run for one piece of work, names a new and empty file for the round, so a reply from an earlier round is never read by mistake.

A path that cannot be read is refused by name. Standard input keeps working. The build routes still use it; they change over with TQ-500g-1-xxix.
