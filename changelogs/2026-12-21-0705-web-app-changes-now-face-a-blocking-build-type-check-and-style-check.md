---
title: Web-app changes now face a blocking build, type-check and style check
date: "2026-12-21"
time: "07:05"
type: manual
components:
  - build_pipeline
summary: "Two new blocking CI jobs build, type-check and lint leafcutter-web/ on every pull request that changes it."
description: "BP-1400a-1 and BP-1400b-1 add the jobs 'Web app build and type-check (BP-1400a-1)' (next build, which runs tsc) and 'Web app style (next lint) (BP-1400b-1)' (next lint --max-warnings 0) to ci.yml. Neither job can be marked continue-on-error. Both share one detect step: a pull request that changes no file under leafcutter-web/ gets a passing no-op, a push to main always runs the checks, and a diff that cannot be computed fails the job. The tests for BP-1400a-1-i and BP-1400b-1-i run the web app's own tsc and ESLint and show that a type error and a raw apostrophe in JSX both make the check fail. Adding the two names to the required checks is BP-1400a-4."
breaking: false
---

## Entry
