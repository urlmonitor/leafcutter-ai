---
title: "Package boundary lists the module that runs existing tests"
date: "2026-12-31"
time: "08:45"
type: manual
components:
  - decision_kernel
summary: "The package boundary now names the module the build run will use to run existing tests, and the three file-choice modules it builds on, as shipped."
description: "Preparation for DK-900b-1-xii, because a run's coder cannot change this file. Files modified: config/package_boundary.json."
breaking: false
---

## Entry

The next requirement of the build run, DK-900b-1-xii, adds one kernel module and ships three existing ones with it. The list of shipped files is a configuration the coder of a run may not write, so the four lines are added beforehand. Nothing is installed differently until the requirement is built.
