---
title: "The wrong-version gate says what it runs and keeps it for review"
date: "2026-12-26"
time: "05:54"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The gate's finish step now says openly that it runs deliberately weakened copies of the code, and keeps the reply and the prepared versions so they can be read later."
description: "wrong_version_gate.py finish takes an optional --statement with one accepted text, prints the same statement as its first error-stream line and in its answer, and adds prepared_versions and kept. The reply and the versions are kept under the git directory. TQ-500g-1-xxviii."
breaking: false
---

## Entry

The finish step runs weakened versions of the code to see whether the tests notice. Somebody who read only its command or its log could not tell. The step now says so in plain words: "runs deliberately weakened copies of the code, to test the tests".

- `--statement` puts this text into the command itself. Only this text is accepted, and it changes nothing else.
- The first line on the error stream and the answer carry the same statement, whether the work passes, is refused or times out.
- The answer lists each prepared wrong version with the files it alters, and says where the reply and the versions can be read.
- The reply is kept exactly as received. A later round does not move or remove what an earlier one kept.
- Everything is kept under the git directory, so it cannot be committed with the work.
