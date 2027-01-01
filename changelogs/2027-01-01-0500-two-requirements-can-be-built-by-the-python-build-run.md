---
title: "Two requirements can now be built by the Python build run"
date: "2027-01-01"
time: "05:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "The start of the run refused DK-900b-1-xvi and DK-1300a-1 because they declared files that are not Python."
description: "Non-Python files taken out of declared_files; five kernel modules entered in advance in config/package_boundary.json. No program code or criteria changed. Refs DK-900b-1-xvi, DK-1300a-1."
breaking: false
---

## Entry

A Python build run may only write .py files, so it refused both requirements at the start. The package list now holds their new modules before they exist. The reference page on wrong-version pins is updated after DK-900b-1-xvi is built.
