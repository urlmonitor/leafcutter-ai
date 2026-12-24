---
title: "Editor fetch named as the likely cause of workspace fetch failures"
date: "2026-12-24"
time: "12:00"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "Records on KI-BO-20261223 that the editor's automatic git fetch, racing the workspace maker in new clones, is the likely cause of the 'reference already exists' failures, and repoints DK-700f-5-v to its resolved known issue."
description: "KI-BO-20261223-fetch-prune-fails-reference-already-exists gains a 2026-12-24 finding with the evidence, a workaround (turn off git.autofetch for the folder holding the workspaces) and a fix direction for the maker. DK-700f-5-v's criteria now name the resolved/ path of the manifest-conflict known issue, with the amendment recorded in amended_by."
breaking: false
---

## Entry

The repeated "reference already exists" failures when the workspace maker fetched into a new clone now have a likely cause on record. The editor's automatic git fetch was starting in the same new clone a few seconds after it appeared, and the two fetches collided. With automatic fetch turned off for the folder that holds the workspaces, later clones had no such collision. The known issue lists the evidence, that workaround, and a possible maker-side fix. Separately, criterion DK-700f-5-v now points to the resolved location of the manifest-conflict known issue.
