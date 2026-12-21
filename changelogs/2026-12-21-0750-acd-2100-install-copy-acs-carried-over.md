---
title: "AC planning for the in-repo install copy issue carried into the store"
date: "2026-12-21"
time: "07:50"
type: manual
components:
  - ac_driven_dev
summary: "Adds six acceptance criteria planned on 2026-09-28 for KI-ACD-20260927 (a run's support scripts are picked from the install inside the repository rather than the install the run came from), carried over unchanged from the unpushed ac-authoring/ac-20260928 workspace. No code changed."
description: "New ACs: ACD-2100a-1-i, -ii, -iii, -iv, ACD-2100a-4-i and ACD-2100d-4-i, all readiness draft. Parents ACD-2100a-1, ACD-2100a-4 and ACD-2100d-4 gain the new children in covered_by and go back to work_status todo (with an amended_by note) because they gain todo children. The new records await approval."
commits:
breaking: false
---

## Entry

When two installs of the route's support files sit on one machine, a run can execute the copy
inside the repository instead of the one it was started from. The acceptance criteria planned
for that in September were stuck in a workspace that was never pushed. They are now in the
store, unchanged: a run uses its own install's support scripts, says which one it used, keeps
working when the install is moved, keeps its pause records with the repository, and the
reference page explains where scripts came from and where data landed. Nothing is built yet,
and the six new records still wait for approval.
