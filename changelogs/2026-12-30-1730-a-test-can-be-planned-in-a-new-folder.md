---
title: "A test can be planned in a folder that does not exist yet"
date: "2026-12-30"
time: "17:30"
type: manual
components:
  - ac_driven_dev
  - testing_quality
summary: "A planning run accepts a new test folder when the requirement's own file list announces a new file in it. A mistyped folder is still refused."
description: "The rule check on test designs reads the declared files before it refuses a missing target folder (ACD-2500c-1-ii). Without declared files a missing folder is refused as before."
breaking: false
---

## Entry

A planning run was refused for naming a new test folder, although the requirement declared a new test file in exactly that folder. The author then wrote a wrong, existing folder into the plan.

- A missing test folder is accepted when the declared files list a file to be created directly in it.
- It is still refused when its name is mistyped, when the new file lies in a subfolder, when the file is declared as existing, or when only the test entry itself says "to be created".
- On a requirement without declared files, a missing folder is refused as before.
- An existing install has to be built again to get the new check.
