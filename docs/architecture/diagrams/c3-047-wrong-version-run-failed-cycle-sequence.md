---
title: "Wrong-Version Run, When a Cycle Goes Wrong — Sequence Diagram"
description: "L3 sequence diagram of the failure branches of one wrong-version run: the database run and its re-deploy trap, a run cut short, a hard kill, and a put-back that fails in the throwaway copy or in the test database."
type: architecture
diagram_type: sequence
flight_level: L3-Component
status: draft
root: true
created: 2026-12-25
last_updated: 2026-12-25
source_ticket: null
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/architecture/diagrams/c3-036-wrong-version-run-sequence.md
  - docs/reference/wrong-version-runs.md
related_code:
  - scripts/build_orchestration/wrong_version_gate.py
  - scripts/build_orchestration/wrong_version_runner.py
  - scripts/build_orchestration/_wvr_gate.py
  - scripts/build_orchestration/_wvr_copy.py
  - scripts/build_orchestration/_wvr_copy_files.py
  - scripts/build_orchestration/_wvr_origin.py
  - scripts/build_orchestration/_wvr_origin_plugin.py
  - scripts/build_orchestration/_wvr_pytest.py
  - scripts/build_orchestration/_wvr_verdict.py
  - scripts/build_orchestration/_wvr_db.py
  - scripts/build_orchestration/_wvr_db_plugin.py
  - scripts/build_orchestration/_wvr_scope.py
  - templates/workflows-js/fast-lane-ship.js
  - templates/workflows-js/build-ticket.js
tags:
  - wrong-version-runs
  - TQ-500g-5-ii
---

# Wrong-Version Run, When a Cycle Goes Wrong — Sequence Diagram

> **Parent document:** [Wrong-Version Run — Sequence Diagram](c3-036-wrong-version-run-sequence.md)

The parent page shows the run from the route to the verdict (Diagram 1) and one cycle
(Diagram 2). This page holds Diagram 3: the branches where a cycle goes wrong. The result
words and stop reasons in the labels are the ones the
[wrong-version runs reference](../../reference/wrong-version-runs.md) lists.

## Diagram 3 — When a cycle goes wrong

```mermaid
sequenceDiagram
    autonumber
    actor Route as Build route
    participant RUN as wrong_version_runner.py run
    participant GATE as RunGate (_wvr_gate)<br/>copies + journal.json
    participant PY as pytest child<br/>(-p _kind_plugin -p _wvr_db_plugin)
    participant DB as test database

    Note over RUN,DB: A database run: a .sql file is altered over a requires_db test (_wvr_db.begin)
    RUN->>PY: run_selected with _wvr_db_plugin (config and findings in temp files)
    PY->>DB: pytest_sessionstart: install the wrong version's definitions
    PY->>DB: after each database test's call phase: read pg_proc on its own connection
    DB-->>PY: the body each object holds (findings file)
    RUN->>DB: after the file put-back, _wvr_db.finish: _wvr_db_plugin.py put-back<br/>(re-install the code as written, re-read the catalogue)
    alt _wvr_db.judge: the catalogue held the code as written (the suite re-installed it)
        Note over RUN: row invalid: "the suite put the correct code back before the tests ran:<br/>&lt;object&gt; held the code as written"
    else neither version, unreadable, or no capture
        Note over RUN: row not_run
    end

    alt cut short: timeout, crash, or interruption (SIGTERM/SIGBREAK become KeyboardInterrupt)
        RUN->>GATE: restore() runs first, in the finally block, before anything else
        Note over RUN: rows not_run "the run was cut short (...)". An interruption also ends the loop.
    else hard kill: the process dies while the copy holds the wrong version
        Note over RUN,GATE: The workspace is as written. The copy and its record stay behind.
        Route->>RUN: next run step or the route's recover step on a resumed drive
        RUN->>RUN: sweep removes the copy#59; nothing of it is put back
        RUN->>GATE: recover_all puts back only journals naming the workspace (older version)
        RUN-->>Route: {restored, ok, copy_dir, detail} (ok false: the route halts)
    end

    alt the file put-back in the copy failed (still differs, or could not be put back or read)
        GATE-->>RUN: "the code may still be altered: &lt;path&gt; ... the copy of the code<br/>as written is kept at &lt;absolute path&gt;"
        RUN-->>Route: the drive stops: no later wrong version runs, reason names the kept copy
    else the database put-back failed
        RUN->>RUN: the put-back reports install_failed, mismatch, reread_failed or unreadable
        RUN-->>Route: the drive stops: "the database was not put back: &lt;objects&gt; ..."
    end
```

## Legend

| Element | Meaning |
|---|---|
| Participant box | One party in the run: the route, the runner, the gate files, the pytest child, the test database |
| Numbered solid arrow (`->>`) | A call, a dispatch or a write, in time order |
| Dashed arrow (`-->>`) | A reply, or a result going back |
| Arrow from a participant to itself | Work inside one process with no other party involved |
| `alt` / `else` block | Outcomes that exclude each other. Only one of them happens |
| `Note over` | A fact about the step, or the row it produces |

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-25 [documentation-expert, TQ-500g-1-xxvii]: Split out of
  c3-036-wrong-version-run-sequence.md, which was over the doc length limit.
  Diagram 3 is moved unchanged and keeps its number. Number 047 is the next free
  one on origin/main and on this branch. root: true for the same reason as the
  parent page (check-mermaid-parent-link refuses an L3 parent for an L3 diagram),
  so the parent link is in prose and related_docs only.
====================================================================
-->
