---
title: "Web tests run on Windows, and the green check also checks their types"
date: "2026-12-28"
time: "22:00"
type: manual
components:
  - build_orchestration
  - testing_quality
summary: "The red check, the green check, the wrong-version runs and the done proof can now judge vitest tests on Windows, and a requirement with TypeScript tests is green only when the project's type check is clean."
description: "vitest is started with node on the package's own entry file and its report is read as UTF-8. The green check runs the project's TypeScript compiler without writing files and returns its first 20 error lines."
breaking: false
---

## Entry

On Windows no vitest test could be judged, because the shell script in `node_modules/.bin` cannot be started there.

- vitest is now started with `node` on the package's own entry file, on Windows and on Linux. A project without that file is started as before.
- Test titles with special characters such as `&`, `|`, `%` or quotes select the right test, and reports with umlauts or symbols are read correctly.
- When a requirement has TypeScript tests in a project with a `tsconfig.json`, the green check also runs the type check of the whole project. A type error, a missing compiler or a check that takes longer than 300 seconds is not green, and the answer says why.
- Projects that split their settings over several `tsconfig` files are checked part by part, and projects marked `composite` can be green. A check that covered no file of the web package is not green, for example when the `tsconfig.json` at the root of the repository lists only other folders.
- vitest, the compiler and `tsconfig.json` are also found at the root of the repository, so one install can serve several packages. Tests of one requirement in two web projects each run in their own project.
- When vitest cannot start, the green check names the tests that were not judged instead of calling the requirement uncovered, and still lists failing Python tests.
- Requirements with Python tests get the same answer as before.
