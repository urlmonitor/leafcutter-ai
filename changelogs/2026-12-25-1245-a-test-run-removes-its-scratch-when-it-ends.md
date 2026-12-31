---
title: "A test run removes its scratch files when it ends"
date: "2026-12-25"
time: "12:45"
type: manual
components:
  - testing_quality
  - build_orchestration
summary: "Test runs no longer leave their folders behind: nothing stays after a run without a failed test, and of the finished failed runs only the newest one per project path stays."
description: "BO-4400f-2. Read-only files survived the old removal silently, every failed run kept all its folders, and runs that never reached pytest_sessionfinish removed nothing. The shared reference layout is now removed too. On Windows the check whether a folder's owner still runs no longer uses os.kill(pid, 0)."
breaking: false
---

## Entry

A run without a failed test now leaves nothing in the scratch location, read-only files included. A link is never followed, and what cannot be removed is named in a warning that does not change the exit code.

A run with a failed test and retained scratch keeps only the failed tests' folders (and `tmp_path_factory` folders where a failed test uses or might use them) and removes the finished earlier failed runs of the same project path on the same machine. Folders of another project, machine or route, of a running process or without a readable label stay.

The process that started a run removes its shared reference layout. A run that is killed still cleans up nothing.

On Windows, `scratch.py` asks with `OpenProcess` and `WaitForSingleObject` whether an owner is alive. `os.kill(pid, 0)` sent Ctrl+C there and called ended processes alive.
