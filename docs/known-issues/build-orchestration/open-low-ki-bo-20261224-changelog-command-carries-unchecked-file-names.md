---
title: "KI-BO-20261224-changelog-command-carries-unchecked-file-names — the fast lane's changelog command carries the coder's list of changed files without checking it for shell characters"
description: "low — fast-lane-ship.js puts files_modified from the coder's reply into the changelog_payload command between double quotes. A name with a double quote, a dollar sign or a backtick would change the command. TQ-500g-1-xxx checks ids and the workspace path but not this list. The refusal it adds (input_refused) also does not name the workspace left behind. Found in review; never seen in a run."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
---

# KI-BO-20261224-changelog-command-carries-unchecked-file-names — the fast lane's changelog command carries the coder's list of changed files without checking it for shell characters

> Filed 2026-12-24. Index: [build-orchestration.md](../build-orchestration.md).

- **Severity:** low. The names come from the lane's own coder, and no file in the repository has
  such a name. Nothing went wrong in a run.
- **Status:** open, no AC.
- **Occurrences:** 0 in a run. Found on 2026-12-24 in the review of `TQ-500g-1-xxx`.
- **First seen:** 2026-12-24 · **Last seen:** 2026-12-24
- **Where** (`templates/workflows-js/fast-lane-ship.js`, as changed by `TQ-500g-1-xxx`):
  - `changelogPayloadInvocation`: `--files-modified "${filesModified.join(",")}"`, where
    `filesModified` is `coderResult.files_modified`.
  - `inputRefused()`: the answer of a refused id or path.

## Symptom

None so far. Two gaps, from reading the code:

1. A file name that holds `"`, `$` or a backtick would end the quoted word or be expanded by the
   shell. A name with a comma would be read as two files.
2. When the workspace path or a build-set id is refused, the workspace already exists. The
   message names the refused value but not the workspace that is left behind.

## Mechanism

`TQ-500g-1-xxx` checks values where they enter the script: the AC id, the workspace path and the
build-set ids. The list of changed files enters later, in the coder's reply, and is outside that
criterion.

## Workaround

None needed. After an `input_refused` answer, list the workspaces and clear the one named after
the AC.

## Fix direction (not decided)

- Take the list of changed files from git instead of the coder's reply, or refuse names with those
  characters through `inputRefused()`.
- Add the workspace path to the refusal when a workspace exists.
- The script may not grow (`KI-BO-20260930-fast-lane-ship-is-649-lines-over-and-cannot-grow`).
