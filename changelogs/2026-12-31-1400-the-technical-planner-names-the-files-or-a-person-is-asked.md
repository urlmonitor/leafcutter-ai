---
title: "The technical planner of a planning run is sent files to choose from, and a requirement without files stops at its step"
date: "2026-12-31"
time: "14:00"
type: manual
components: 
  - decision_kernel
  - ac_driven_dev
summary: "Builds DK-900d-1-vii, DK-900d-1-viii and DK-900d-2-vii. A planning run passed on a code requirement that named no files and failed two steps later. The planner is now sent the files a search proposes, an answer without files is asked for once more and then put to a person, and the question of a gate shows the notes of the role that drafted."
description: "New kernel/graphs/planning/evidence/file_proposals.py: the proposals of the existing file search (DK-900b-6-i) for each handed requirement, path, reason and excerpt, 16,000 bytes for all. New kernel/standalone_agent/families/declared_files.py: a requirement that edits or creates code or documentation without declared_files, or that declares an absent file as existing, is refused with its id and the way out. After a second such answer the run waits at the gate of the planner with the reason, the drafts and the choices edit and cancel; it does not fail and the test designer is not called. Notes (anomalies) of an author step or of the triage are shown in the question, 500 characters per note and 3000 in all. The nodes and edges of the route are unchanged, so waiting runs go on. The offline stand-in of the planner names a file. AC store: the three records done; DK-900d-2-vi, DK-900b-2-vii, DK-900d-3 and DK-900b-6-i say what changed for them."
breaking: false
---

## Entry

A planning run now sends its technical planner a list of files that probably have to change for each
requirement. If the planner still names no files for a change to code or documentation, it is asked
once more. If that does not help, the run waits for you and says which requirement lacks its files;
answer with `edit -- <the files>`. The question of every planning gate also shows what the role that
drafted noted, for example what it could not find.
