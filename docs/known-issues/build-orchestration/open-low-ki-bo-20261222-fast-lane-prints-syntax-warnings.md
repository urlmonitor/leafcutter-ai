---
title: "KI-BO-20261222-fast-lane-prints-syntax-warnings — fast_lane.py prints SyntaxWarning invalid escape sequence lines on stderr: '\\d' from scan_ac_store.py's trailing decision-history string on import, and '\\c' (and a second '\\d') reported as <unknown> from test files that the covers-tag reader parses with ast.parse"
description: "low — scripts/ac_store/scan_ac_store.py:1016 opens a non-raw module-level string whose line :1101 contains '\\d+', so importing it (fast_lane.py mark_done --help is enough) prints 'SyntaxWarning: invalid escape sequence '\\d''. test_enforcement.py:175 calls ast.parse(source) with no filename, so a test file with an invalid escape is reported as <unknown>:<line>; unit_tests/build_guards/test_retired_command_outputs.py:174 has '.claude\\commands\\still-shipped.md', matching the observed <unknown>:174 '\\c'. The <unknown>:1016 '\\d' source was not identified. No behaviour changes; the lines are noise in the relayed stderr of lane steps."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
  - ac_store
related_docs:
  - docs/known-issues/build-orchestration.md
---

# KI-BO-20261222-fast-lane-prints-syntax-warnings — invalid escape sequences surface as SyntaxWarnings in fast-lane steps

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** low. Noise only. It matters a little because lane steps relay stderr to an agent,
  and extra warning lines have broken step readers before
  (`KI-BO-20261023-fast-lane-step-reader-rejects-relay-noise`, resolved). Python plans to make
  invalid escape sequences an error in a future version, at which point these become real failures.
- **Status:** open, no AC.
- **Occurrences:** seen on the TQ-700 branch (2026-12-22) as `invalid escape sequence '\d'` at
  `<unknown>:1016` and `'\c'` at `<unknown>:174`. Reproduced on `origin/main` `5a3a0429c`:
  `python -X pycache_prefix=/tmp/claude-scratch/pyc-fl <ws>/scripts/build_orchestration/fast_lane.py mark_done --help`
  prints `scripts/ac_store/scan_ac_store.py:1016: SyntaxWarning: invalid escape sequence '\d'`
  (the `pycache_prefix` forces a fresh compile; with a cached `.pyc` the warning does not print).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (at `origin/main` `5a3a0429c`):
  - `scripts/ac_store/scan_ac_store.py:1016` — the trailing `"""` DECISION HISTORY string (not raw);
    its line `:1101` contains `\d+`. Reported at import, with the file's path.
  - `scripts/ac_store/test_enforcement.py:175` — `tree = ast.parse(source)`, no `filename`, so a
    SyntaxWarning in a parsed test file is reported as `<unknown>:<line>`.
    (`scripts/ac_store/covers_tag_identity.py:135` parses the same way.)
  - `unit_tests/build_guards/test_retired_command_outputs.py:174` —
    `".claude\commands\still-shipped.md"` in a normal string: `\c` and `\s` are invalid escapes.

## What is not confirmed

- The `<unknown>:1016` `'\d'` the operator saw. It may be a test file parsed by `ast.parse`, or
  `scan_ac_store.py` parsed as source by another reader; no test file with a `\d` escape at line
  1016 was found in this pass.
- Which `fast_lane.py` subcommand parsed the test tree. `mark_done --help` alone shows only the
  import-time warning; the `<unknown>` lines need a command that scans `--test-root`.

## Fix direction

Make the strings raw (`r"""` for the decision-history block; `r".claude\commands\..."` or
forward slashes in the test), and pass `filename=str(path)` to `ast.parse` so any future warning
names its file. A repo-wide `python -W error::SyntaxWarning -m compileall -q scripts unit_tests`
in CI would keep new ones out.
