---
title: "The wrong-version runs find a declared vitest test by its title and run it under vitest"
date: "2026-12-09"
time: "19:30"
type: manual
components:
  - build_orchestration
  - testing_quality
summary: "A frontend ticket whose requirement declared vitest tests with must_catch could never finish: wrong_version_gate.py finish reported every one as 'declared test not found' and stopped with unfinished, although each test existed under exactly that title. The runner's tag reader scanned .py files only, its scope dropped every TypeScript tag, done_proof names no TypeScript test, and the runner could only launch pytest. A TypeScript covers tag is now named by the title of the it()/test() call it sits in, and those tests run under vitest with --testNamePattern on the baseline and under each wrong version. A .spec.tsx file now counts as a test file to the runs."
description: "TQ-500g-1-xix (new): scripts/build_orchestration/_wvr_vitest.py (new) names TypeScript tags by their it()/test() title and runs the selected titles under vitest; _wvr_records.covers_tags scans .ts/.tsx; _wvr_scope.resolve_scope keeps titled TypeScript tags as vitest nodes; _wvr_pytest.run_selected folds the vitest reading into its run; _fl_vitest_red._launch takes a name pattern and shares message_kind; _wvr_paths.py (new) holds the path rules moved out of _wvr_scope, with .spec.tsx as a test suffix; docs/reference/wrong-version-runs.md updated; test unit_tests/build_orchestration/test_tq500g1xix_vitest_wrong_versions.py."
commits:
breaking: false
---

## Entry

The check that holds each guarding test to the wrong versions it names only knew Python
tests. For a frontend ticket it could not find any vitest test the requirement declared, so it
reported each one missing and the ticket could never finish. It now finds a vitest test by its
title, runs it under vitest on the finished code and on each wrong version, and still refuses a
declared name that no tagged test carries.
