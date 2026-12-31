---
title: "Wrong versions run only in a throwaway copy"
date: "2026-12-25"
time: "15:30"
type: manual
components: 
  - testing_quality
  - build_orchestration
summary: "The wrong-version runs alter code only in a copy outside the workspace, so a killed run can no longer leave altered code behind."
description: "wrong_version_runner.py run and the load check of the list step make a throwaway copy of the workspace, uncommitted and ignored files included, and apply every alteration there. A test that reads the workspace's code is reported invalid. LEAFCUTTER_WRONG_VERSION_COPY_LIMIT_MB sets the size limit. TQ-500g-1-xxvii."
breaking: false
---

## Entry

The wrong-version runs used to alter the code in the workspace and put it back afterwards. A run that was killed at the wrong moment could leave a wrong version in the source file. The runs now work in a copy outside the workspace, and the workspace files never change.

- The copy holds uncommitted, new and ignored files, `.env` included. It is private to the user and removed after the run. A copy that cannot be removed is named in the result.
- Virtual environments and caches are left out. `node_modules` is copied only for the vitest projects in scope.
- When the ignored files are larger than 2 GB, no copy is made and the work does not pass. `LEAFCUTTER_WRONG_VERSION_COPY_LIMIT_MB` sets another limit.
- A test that loads the code through the workspace's absolute path is now reported as invalid, because it never saw the wrong version. Such a test must find the code from its own file's place.
- Code left altered by a run of the older version is still put back.
