---
title: "Acceptance criteria: test files can't be changed until the test root's README has been read"
date: "2026-12-15"
time: "08:07"
type: manual
components:
  - infrastructure
summary: "Adds INF-400d-4 (six L3 children) and INF-400d-5 (one L3 child) under INF-400d. INF-400d-4 adds unit_tests/ and tests/ to the README read guard, so a substantive edit there is refused until that root's own README has been read. INF-400d-5 lets an operator ask whether that gate is actually enforcing. Re-filed from the unmerged branch ac-authoring/test-readme-gate (2026-09-01), which couldn't be committed there because of build drift. A check against main found none of it covered."
description: "New INF-400d-4.yaml, INF-400d-4-i..vi.yaml, INF-400d-5.yaml and INF-400d-5-i.yaml in docs/acceptance-criteria/infrastructure/INF-400-agent-learning/ (readiness: approved on 2026-09-01, priority high, work_status todo). INF-400d covered_by gains INF-400d-4 and INF-400d-5. That brings INF-400d to 5 of its 5 permitted L2 children, with no child_limit_override. The records are carried over byte-for-byte. INF-400d and its earlier children are unchanged on main since the branch was cut, and approval_hold_report.py finds none of the nine held under main's current hold checks. No code changed."
commits:
breaking: false
---

## Entry

`templates/hooks/readme_read_guard.py` already makes an agent read a folder's README
before changing files in a few gated directories. The two test roots are not among them.
That means the test-writing guide in `unit_tests/README.md` is advice an agent can skip.
INF-400d-4 adds `unit_tests/` and `tests/` to the gated set. A substantive edit under
either root is then refused until that root's own README has been read in the session.
Reading one root's README does not unlock the other. Its six L3 children cover these
cases:

- a README that changed after it was read;
- folders inside a root that the guard might otherwise exempt by name;
- the existing small-edit carve-out;
- symlinked layouts that stop the gate from matching;
- creating a new test file;
- the bypass switch, which now has to leave a durable record each time it lets a change
  through.

The guard fails open: when it errors, it lets the change through. So an edit going
through doesn't show whether the gate is working. INF-400d-5 adds an operator query that
answers "enforcing" or "not enforcing, because …" for each root. It gets the answer by
putting a test payload through the guard process, not by reading the guard's list of
gated directories. It also reports which copy of the guard it examined. That matters
because the copy the harness runs and the copy in `templates/` can differ.

The nine criteria were approved on 2026-09-01 at priority high. INF-400d is now at its cap
of five features, so any further feature under it needs a tree split first.
