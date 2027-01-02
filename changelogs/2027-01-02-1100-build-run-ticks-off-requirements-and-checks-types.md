---
title: "A build run ticks off every line of the requirement and checks types before its pull request"
date: "2027-01-02"
time: "11:00"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: "The code review answers every line of the requirement, and the green gate runs the pull request's type check."
description: "Built acceptance criteria: DK-900b-1-xix, DK-900b-1-xx. New: kernel/standalone_agent/families/review/checklist.py, kernel/graphs/build_run/type_check.py, scripts/build_orchestration/type_check.py. Changed: the verdict of the standalone reviewer (new required key checklist), scripts/ci/mypy_ratchet.py (judges uncommitted files, checks for linux), the green gate. Two repairs of DK-1300a-1."
breaking: false
---

## Entry

- The code review of a build run says for every outcome of the criteria, every technical requirement and every
  declared file the change left alone whether it is met and where that shows. A list that leaves a line out or
  contradicts itself is refused and asked for once more. An untouched file counts as met only when the requirement
  says that it is only read or used as it is.
- A line that is not met goes back to the coder or the test writer like a serious finding, also when the reviewer
  has only medium findings besides. The pull request shows the list.
- The green gate runs the project's own type check on the drafted code and tests, before they are committed. A new
  error goes to the author of its file. A project without the check, or a Python without mypy, is told so in the
  pull request; a check without a verdict stops the run.
- `scripts/ci/mypy_ratchet.py` always checks for linux, as GitHub does; on Windows it reported errors GitHub does not.
- Repair: a build run stopped by an earlier version could hold an answer that did not name its question. Continuing it
  cancelled the run. The answer now counts for the waiting question, and no decision never cancels.
- Repair: the test block failed on an answer that was a text or had no action, and then on every later answer too.
  Such an answer now decides nothing and the block waits on.
