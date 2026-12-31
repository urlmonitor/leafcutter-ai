---
title: "The done check searches only the checkout that holds the tests"
date: "2026-12-28"
time: "15:00"
type: manual
components:
  - testing_quality
  - build_orchestration
summary: "Marking a record done in a kernel build run searched every workspace on the machine; it now searches only the checkout that holds the tests."
description: "The record store of a kernel build run lies outside the workspace. The reachability check took the common parent of the two folders as the project."
breaking: false
---

## Entry

The check that decides whether a record may be marked done took the common parent folder of the record store and the tests as the project. A kernel build run keeps a copy of the store in its run folder, so that parent held the main checkout and every workspace, and marking done ran over its time limit.

- When the record store lies outside the git checkout that holds the tests, the check now searches that checkout only. It also reads that checkout's reachability exemptions. Otherwise nothing changes.
- Each of the two reachability checks now searches a module name once, not once per test and import.
