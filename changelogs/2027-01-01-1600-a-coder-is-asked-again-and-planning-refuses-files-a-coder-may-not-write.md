---
title: "A coder that names a wrong file is asked again, and planning refuses files a coder may not write"
date: "2027-01-01"
time: "16:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Two build runs stopped for a person: planning had named a .md and a .json for the Python coder, and a coder twice returned an undeclared module without being told."
description: "DK-900d-1-xii and DK-900b-2-xii."
breaking: false
---

## Entry

The technical planner could declare a documentation page or a .json file for a requirement that a coder builds. Planning accepted it, and the build run refused to start. Planning now refuses such a file, new or existing, names it with the way out, and asks the planner once more. It uses the same rule as the start of a build run. The requirements of page authors are not judged.

A coder whose answer named an undeclared or not allowed file ended the step, and the coder never learned why. The same step is now asked once more with the reason, the file names and the files it may give. A second refusal stops the step as before. No file becomes allowed and nothing is dropped from an answer. The test writer and the page authors are refused as before.
