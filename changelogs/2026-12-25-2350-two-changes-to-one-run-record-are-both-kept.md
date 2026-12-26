---
title: Two changes to one run's record at the same moment are both kept
date: '2026-12-25'
time: '23:50:00'
type: manual
components:
- decision_kernel
- build_orchestration
summary: A cancel or a new workspace written at the same moment as another change is no longer lost.
description: 'DK-900f-2-ii. Every accepted change to the record of a run now raises its revision number, both in the file store and in the in-memory store, so a second writer still holding the old number is turned back and reads the record again. Taking over an existing run record now decides what to fill in from the record it has just read. A writer that finds the record changed on every try gives up and writes nothing of its change. It normally reports an error saying that the record kept changing. The exception is the note that a background run failed: it only logs a warning.'
breaking: false
---

## Entry

A change to a run's record could be lost without a word. Graph runs wrote back
the state revision they had read, so two processes writing at once both passed
the comparison and the later one replaced the earlier one.

The run store now raises the number itself in the locked step that compares and
writes. The second writer is turned back, reads the record again and adds its
change to what is there. A writer that loses on every try gives up and writes
nothing of its change. It normally reports an error saying that the record kept
changing; a cancel of a decision run does so with its own cancel error. The one
exception is the background worker noting that a run failed: it only logs a
warning, because the failure itself is already being reported.

The number in `run.json` can now be higher than the number of the run's graph.
Answers are still checked against the number in the question. Existing records
need no migration.
