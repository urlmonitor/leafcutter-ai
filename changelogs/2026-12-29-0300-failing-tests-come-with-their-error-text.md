---
title: "Failing tests come with their error text"
date: "2026-12-29"
time: "03:00"
type: manual
components:
  - build_orchestration
summary: "The red and the green check of the fast lane now say what each failing Python test failed with."
description: "verify_red_baseline and verify_green_and_coverage add an errors list (nodeid, error, test_line, raised_at, signature) from the same single pytest run (BO-2400a-4-v). Verdicts and test lists are unchanged."
breaking: false
---

## Entry

Until now both checks gave the coder only the names of the failing tests.

- For each failing Python test the answer now holds the error message, the line of the test where it failed, the line where the error was raised, and a signature that is the same in another scratch folder.
- The tests still run once. An answer without a failing test is unchanged.
- With many failing tests the error texts get shorter (down to 150 characters), so that all of `errors` usually stays below about 20,000 characters.
- The tests see the same environment and search path as before. An interpreter that cannot load the plugin (for example one started with `-E`) gives no texts and the same answer as before.
- Scratch, home and project folders are masked in the signature, and the contents of an `environ({...})` printout are left out of the error.
- No text is given for Vitest tests, for a run that cannot import a test file (it ends unfinished and names no failing test), or for tests the red check reports as inconclusive.
- A parametrised test gets the text of the one case the check already names.
