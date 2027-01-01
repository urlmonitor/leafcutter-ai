---
title: "Reference: Code-Aware Test Design Step"
description: "Lookup reference for the code-aware test design step: the deterministic design pre-pass (CLI, report shape, state and scope rules, the same-type and same-area definitions, determinism and failure behaviour) that gives the code-aware agent its file facts."
type: reference
status: active
created: 2026-10-14
last_updated: 2027-01-01
components:
  - ac_store
  - ac_driven_dev
related_docs:
  - docs/reference/test-intent.md
  - docs/reference/requirement-rule-check.md
  - docs/reference/technical-planner-role.md
  - docs/reference/ac-declared-files.md
  - docs/architecture/adrs/ADR-071-test-intent-is-not-a-test-contract.md
  - docs/architecture/adrs/ADR-072-code-aware-test-designer-may-read-source.md
  - scripts/ac_store/design_prepass.py
  - scripts/ac_store/_rc_design_grounding.py
  - scripts/ac_store/_file_findings.py
  - scripts/ac_store/_rc_file_findings.py
---

# Code-Aware Test Design Step

The code-aware step writes the test design (`test_spec`) for requirement records that carry `test_intent` (ADR-071); its agent may read source files (ADR-072). This page defines the parts of the step that scripts decide, so the agent never guesses them. Later sections are added by the tickets that build the other parts.

---

## Design pre-pass

`scripts/ac_store/design_prepass.py` prints the mechanical file facts of a batch, and the existing tests of the declared files. It never writes. Deployed to `<root>/scripts/ac_store/` (`RULE_CHECK_DEPLOY_MAP`).

```
python design_prepass.py --ids A,B,C [--store-root DIR] [--repo-root DIR] [--test-root unit_tests/]
```

| Flag | Meaning |
|---|---|
| `--ids` | Required. Comma-separated record ids. |
| `--store-root` | Default `<repo-root>/docs/acceptance-criteria`. |
| `--repo-root` | Default: nearest ancestor of the cwd holding `docs/acceptance-criteria`. |
| `--test-root` | Default: `testing_context.test_root` of the project's `skills_config.json`, else `unit_tests/`. |

### Report

stdout is exactly one JSON document; every path is repo-root-relative POSIX with no trailing slash on a directory.

```json
{"batch": ["ID"], "records": [{"id": "ID",
  "declared_files": [{"path": "p", "state": "exists | to_be_created | neither"}],
  "test_dirs": [{"path": "d", "exists": true, "found": true}],
  "existing_tests": [{"path": "t", "helpers": ["h"], "helpers_not_listed": 0}],
  "existing_tests_not_listed": 0,
  "reference_files": [{"path": "r", "exists": true, "same_type": true, "same_area": true}]}]}
```

### Rules

| Part | Rule |
|---|---|
| Scope (`batch`, `records`) | An id whose record is a leaf (`level` L2 or L3) and has a non-empty `test_intent`, declared files, or `package_surface: true`. Any other id is skipped silently, so L0/L1 composites are harmless. |
| `declared_files[].state` | The tree wins: on disk is `exists`; else declared `to_be_created` is `to_be_created`; else `neither`. A path with `..` or an absolute form is `neither` and is never resolved outside the repo. A record with no declared files has `declared_files: []`, read as "not evaluated: no declared files". Read only through `declared_files.get_declared_files`. |
| `test_dirs` | The distinct `target_dir` values of the record's `test_spec`, plus `<test-root>/<name of the parent directory>` for each declared file (`scripts/ac_store/x.py` gives `unit_tests/ac_store`); sorted, each with `exists`. The folder of a listed existing test that is not among them is added with `found: true`. |
| `existing_tests` | See [Existing tests](#existing-tests). The key, `existing_tests_not_listed` and `found` are absent when no test is found. |
| `reference_files` | The record's `it_requirements.reference_file_path`, plus, only when `hold_reason` is `reference file pending`, up to 10 candidates: the files in the deliverable's directory with the deliverable's suffix, excluding the deliverable, sorted. |
| Deliverable | The first declared file with state `to_be_created`, else the first declared file. |
| **Same type** | The reference file has the same lower-cased suffix as the deliverable (`.py` and `.PY` match; `.py` and `.md` do not). |
| **Same area** | The reference file has the same parent directory as the deliverable. |

`same_type` and `same_area` are judged from the paths alone; `exists` is a separate fact, so a reference that is not on disk still reports both. The constants (`DEFAULT_TEST_ROOT`, `PENDING_MARKER`, `MAX_CANDIDATES`) sit at the top of the module.

### Existing tests

The search (`scripts/ac_store/prepass_search/found_tests.py`) reads every file of the project that matches `testing_context.naming_pattern` (default `test_*.py`), not only those below the test root. Hidden folders, `node_modules`, `__pycache__`, `site-packages`, virtual environments and nested checkouts are not entered. Declared files are not listed.

| Part | Rule |
|---|---|
| A test concerns a declared file | It, or a helper it uses, imports or names the module or its path (strongest), imports or names its package, or mentions its name as a word (weakest). Names many files share, such as `state`, `answer`, `gate_steps` or `__init__`, never count as a word alone. A declared file that is not code counts only weakly. |
| Order | A test that imports or names comes before one that only mentions. Folders take turns: the next is the folder with the most tests of the declared files not yet reached. A folder counts its own tests and those elsewhere that use one of its helpers. |
| Helpers | The `conftest.py` of the test's folder, and the files it imports from a `tests`, `unit_tests` or `test` folder that are not tests. |
| Bounds | 4 tests per record, 4 helpers per test. `existing_tests_not_listed` and `helpers_not_listed` count the rest. |

The planning run and the standalone run send these files to the designer after the declared, pending and named files, at most 12 files and 150,000 characters; what does not fit is listed in `files_not_supplied`.

The `test design grounding` rule accepts a `target_dir` that is a new folder directly below the folder of a listed test (see [requirement-rule-check.md](requirement-rule-check.md)).

A report taken before a matching test file was added, changed or removed no longer matches: the standalone run refuses it and the pre-pass has to be run again.

### Determinism and failure

Two runs on the same batch and tree give byte-identical stdout: LF only, sorted keys, records sorted by id, lists sorted by path, no timestamps. Any error (an unknown id, an unreadable record, a bad flag) prints nothing on stdout, a message on stderr, and exits non-zero (`1` failure, `2` usage). The workflow treats "no report" as batch failure and does not dispatch the agent.

---

## How the design reaches the record

| Route | The agent answers with | Who writes the record |
|---|---|---|
| `plan-feature.js` | field-targeted edits of the record files | the agent |
| planning run (`leafcutter run plan-feature`) and standalone run | the contents of its fields as structured data, for every handed record | code (`kernel/standalone_agent/families/planning/design_fields/`) |

In a planning run the answer holds, per record id, `test_spec`, `test_design_opened_files`, `file_findings` without `decision`, `file_findings_opened_files` and, for a record that awaits its reference file, `reference_file_path`. The form of the entries is taken from `config/ac_store_schema.json`. Code sets `test_design_authorship` with the date, keeps every finding the technical planner decided (a different verdict in the answer is logged, not stored), clears `hold_reason` when the reference file is filled, sets only that one value in `it_requirements` and leaves every other byte of the record as it is. A remark on or indented below a field of this step goes when the field is replaced. A record whose layout cannot be edited in place is written anew from its data. Every new text is read back first; one that would say something else is refused. An answer of another form, or one that leaves out, adds or repeats a record, is refused and asked for once more; a missing record is never filled in.

### Room in the test folders

In a planning run and a standalone run the designer also gets `test_folders`: for every folder in the pre-pass's `test_dirs`, `files` (what the folder holds), `may_hold` (the limit) and, when no further file fits, `full` with the note that a new folder directly below is allowed. The pre-pass report keeps its form.

The installed commit check for folder density (`scripts/commit_guardian/check_folder_density.py`) decides all of it: what counts as a file, the limit, the set-aside locations and whether one more file is refused. In a git repository the files of the index count. A folder already over the limit is not full, because the commit check only warns there.

The drafted design is refused when it puts more new test files into a folder than the check accepts. The refusal names the tests, the folder, the files it holds and may hold, and goes back to the designer like any other refused draft. The new files of all records of the batch are added up. A test goes into an existing file when `<target_dir>/<name>.py` is there or its `description` names a test file of that folder by its path. Test files a description names that do not exist count one each; the other new tests of one record in one folder count as one file.

A new folder below a full one also has to pass the rule `test design grounding`, which accepts it when the full folder holds a listed existing test or when a declared new file lies directly in it (see [Existing tests](#existing-tests)).

---

## Hand-back of undecided file findings

A file finding whose verdict is not `consistent` waits for a recorded planner decision (`reassign`, `split` or `assignment stands`, a one-sentence reason, `by: it-po`). Whether one is undecided is read from the record on disk (`_file_findings.undecided_findings`), never from an agent's reply; the approval step holds such a record at `reviewed` with the reason `file finding undecided`.

Before the final gate is shown, and only after a passing `rule-check-test-design` on the live path, `plan-feature.js` (`handBackFindings`) reads the hold report. For each requirement held as `file finding undecided` it dispatches `it-po` (label `it-po-findings-round-N`) with the undecided ids and the instruction to record a decision per finding, to make the reassign or split, to touch nothing else and to return `acs_written`. The returned ids join the run, the stage rule check is run again and the hold report is re-read. There are at most 2 rounds. Whatever is still undecided after round 2 is shown at the gate as held, never approved. A `split` creates records with intent and no design; they read `test design pending` (held), and the user's `edit` re-dispatches the designer, whose pre-pass now includes them. A failed dispatch or a failing re-check ends the hand-back and leaves the records held.

---

## See Also

- [test-intent.md](test-intent.md) - `test_intent`, the design fields and the legacy-design predicate.
- [requirement-rule-check.md](requirement-rule-check.md) - the `test design grounding` family that judges the written design.
- [ac-declared-files.md](ac-declared-files.md) - the declared-files seam the pre-pass reads.
