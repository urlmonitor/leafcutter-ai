---
title: "A planning run no longer plans a new test file into a full folder"
date: "2027-01-01"
time: "14:00"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "A planning run tells its test designer which test folders are full and sends back a design that puts a new test file into one. Before, the build refused such a design only after the planning was paid for."
description: "DK-900d-1-xi."
breaking: false
---

## Entry

The test designer of a planning run or a standalone run now sees, for every offered test folder, how many files it holds and how many it may hold. A folder in which no further file fits is marked as full, with the note that a new folder directly below it is allowed.

A drafted design that puts a new test file into a full folder is refused with the test, the folder and both numbers. It goes back to the designer under the same repair rounds as every other refused draft. A test added to an existing file of a full folder is accepted when the description names that file by its path, or when the file carries the test's name.

The numbers and the decision come from the installed commit check for folder density, so a changed limit or set-aside location applies to both. Stored designs of other requirements are not checked again.
