---
title: "AC store: the AC record writer records done only with a passing proof, answers in one closed v1 shape and ships with its docs (ACS-1800e, ACS-1800c)"
date: "2026-12-23"
time: "05:00"
type: manual
components:
  - ac_store
summary: "The AC record writer now refuses work_status done unless the repository's own done proof passes, checked in a scrubbed child process and re-checked under the record lock. It prints one ac_record.answer.v1 JSON answer per request from a closed set of 19 outcomes, is deployed into installs, and is documented in a reference and a how-to. ACS-1800e and ACS-1800c are done."
description: "New scripts/ac_store/_ac_record_done.py and _ac_record_answer.py; changes to ac_record.py, _done_proof_composite.py (unfinished_children on every composite verdict), build_phases_ac_store.py (the six writer modules deployed) and config/ac_record_protected_fields.json (status superseded_by/superseded and superseded_by now need a requirement-defining role). New docs/reference/ac-record-writer.md, docs/how-to/change-a-requirement-field.md and the c3-045 work_status state diagram. ACS-1800e and ACS-1800c test files, seam runners and frozen ACS-1100a-4 fixtures; older via-writer regression tests now build a passing proof tree before marking done."
breaking: false
---

## Entry

Fifth slice of the one trusted AC record writer (ACS-1800).

**Done needs a passing proof (ACS-1800e).** A request that would load
`work_status: done` into a record that is not done yet is refused with
`refused_done_proof` unless `done_proof.verify_done_eligible`, the oracle the commit
hook uses, says the record is eligible.

- The oracle runs in a child process. That process runs `-E -s` with an allowlisted
  environment and a fixed PATH, so a caller's `PYTEST_ADDOPTS`, `PYTHONPATH`, plugins
  or a fake `uv` cannot turn a failing test green.
- The test root is found from the store, never from the caller. No option, keyword or
  supplied verdict stands in for the check.
- The target record and its whole `covered_by` closure are snapshotted with the
  verdict. A change to any of them before the swap answers `refused_changed_after_read`.
- A composite is refused while any child is not done and proven under the hook's own
  rule. That includes a child whose tagged test passes but which is still `todo`. The
  verdict's `unfinished_children` names those children.
- Retiring a record (`status: superseded_by` or `superseded`, or `superseded_by`) now
  needs a requirement-defining role, as the waiver fields already did. A retired record
  passes the done proof with no test, so without this, retire-then-done got around the
  gate.

**One answer, one closed set (ACS-1800c-2, c-3).** Every request prints exactly one
`ac_record.answer.v1` JSON document with 15 keys. Its outcome comes from a closed set of
19 names, each with a fixed exit status. A request run with no store at or above the
working directory now answers `refused_unknown_id` instead of `internal_error`. The six
writer modules are added to the AC-store deploy list.

**Docs (ACS-1800c-4, c-5, e-5).** There is a reference for every request, outcome and
answer field, each tied to the code line it comes from, and a how-to for script, agent
and in-process callers. Each doc has a test: the reference's outcome table must equal
the writer's closed set, and every runnable step of the how-to is run and must produce
the outcome the guide states. The c3-045 diagram shows the work_status states and the
done gate.

Proof:

- The fast-lane green and coverage gate for every AC in this change.
- The wrong-version gate for ACS-1800e-1 to -4 and ACS-1800c-3, with no survivors.
- The AC-store test slice: 1930 passed. The 5 failures are the vitest tests, which need
  leafcutter-web's node_modules (absent locally).
- The review's two high findings (retire-then-done, and a done composite over tagged
  `todo` children) were fixed. Each fix has a test that failed before it.

Not in this change: the `parent` and `stage` answer fields. They are always `null` and
`[]` until ACS-1800f. Migrating the old writers to this one is ACS-1800g.
