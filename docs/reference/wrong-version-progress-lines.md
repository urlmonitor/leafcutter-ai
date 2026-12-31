---
title: "Reference: Wrong-Version Progress Lines"
description: "Lookup for the lines the wrong-version gate writes while it runs: the fields and their order, the steps and events, the file they can be appended to, and how to tell a slow run from a hung one."
type: reference
status: active
created: 2026-12-24
last_updated: 2026-12-24
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/reference/wrong-version-runs.md
---

# Wrong-Version Progress Lines

> **Parent document:** [Wrong-Version Runs](wrong-version-runs.md)

While `finish` runs, it says on the **error stream** what it is doing, so a slow run can be told from a hung one (TQ-500g-1-xxv). Standard output still holds exactly one JSON object. Each line is flushed at once and is also appended to the file named by the environment variable `LEAFCUTTER_GATE_PROGRESS_FILE`, when it is set. A command runner that hands the error stream back only when the command ends does not show the lines earlier; the file can be read meanwhile.

One line, fields separated by ` | `, always in this order:

`gate progress: <step> <event> | wrong version <name> (<n> of <total>) or - | file <test file> or - | <s> s in this step | limit <s> s or - | since a test finished <value>`

| Part | Meaning |
|---|---|
| `<step>` | `sweep`, `preparation`, `run on the code as written`, `wrong version`, `recording of the proven replacements`. |
| `<event>` | `start`, `end`, `file start` (a test file starts) or `still running` (written during a test run after 57 seconds without a line). |
| `<s> s in this step` | Seconds since the whole step began, across all of its test runs. |
| `limit <s> s` | The limit of the **current test run** (or of the preparation or recording command on its start and end lines), not of the whole step. The seconds in the step can therefore exceed it. |
| `since a test finished` | `<s> s ago`, `none yet`, `not known` (vitest reports no per-test event; its line names the file, or the list of files) or `-` on start and end lines. |

A wrong version is shown by its name. Old text, new text and diffs never appear. The writer's `write` step and `list --work-key` run tests under `preparation`; `list` writes its own start and end lines, while for `write` the gate writes them.

**Slow or hung:** a slow run keeps finishing tests, so the time since a test finished starts again and again. In a hung run it only grows.
