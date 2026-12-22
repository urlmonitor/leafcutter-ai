---
title: "The base run names the commit it checked and leaves the workspace exactly as it found it"
date: "2026-12-22"
time: "11:02"
type: manual
components: 
  - testing_quality
  - finalize
summary: "In a --compare-base comparison the base answer now names the full hash of the base commit with commit_dirty false, and the workspace is left untouched."
description: "TQ-700b-4 (branch ac/tq-700-run-tests). The base run executes in an exported tree that has no .git, so run_tests.run_request now records the base ref's resolved commit hash (git rev-parse --verify REF^{commit} in the workspace) and commit_dirty false on the base answer. The base run already used the workspace's interpreter and strict setting, and the export never touches the workspace; the new tests pin both."
breaking: false
---

## Entry

- A before-and-after comparison's base answer names the full commit hash of the base ref, with
  `commit_dirty` false; the current answer names the workspace's commit and whether it is dirty.
- The base run uses the workspace's interpreter and strict setting, so both answers report the same
  interpreter path, version and strict value.
- After a comparison the workspace's HEAD, its edited and untracked files, and its change listing
  are exactly as before.
