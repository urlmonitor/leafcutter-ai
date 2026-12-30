---
title: "A build run builds front-end requirements"
date: "2026-12-30"
time: "12:00"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "A requirement assigned to frontend-coder can be built by a build run: vitest tests first, then the web files, then the checks of the run."
description: "frontend-coder is switched on in the list of producers (BO-3500e-2). Python requirements are built as before."
breaking: false
---

## Entry

A build run used to refuse every requirement assigned to frontend-coder.

What the authors may write:

- The test writer writes vitest tests in files ending `.test.ts` or `.test.tsx`, in the folders the test design names. Every test carries the requirement in a `// covers:` line, in the test or directly above it.
- Every proposed test must be a plain `it(...)` or `test(...)` call, in a plain `describe(...)` or on its own, with a fixed text as title. `.skip`, `.only`, `.todo`, `.fails`, `.each` and other names for these calls are refused. A variable or parameter named `it`, `test`, `describe` or `suite` is refused too when it is used like one, and the message asks to rename it.
- frontend-coder writes only the declared `.ts`, `.tsx` and `.css` files. It never writes a test: a `.test` or `.spec` file, or anything below a `__tests__` folder. The same holds for `vitest.setup`, `vitest.config`, `vitest.workspace` and `vite.config` files and for `__mocks__` folders, even when the requirement declares them.
- A reply that breaks one of these rules is refused before anything is written.

The red check, the green check with its type check and the wrong-version runs judge the result.

What the start refuses before anything is claimed:

- vitest or a package named in the `package.json` of the web project is not installed, or TypeScript is missing where the project has a `tsconfig.json`. The message names `npm ci` and the folder. The start also refuses when node is not found.
- A declared file or test folder belongs to no web project.
- The test design names a test of another framework, such as playwright.
- The id has no letter part, such as UXP-1000. This holds for Python requirements too; until now the run stopped only after it had claimed the requirement.

Changed for every proof that uses vitest: a test file no longer counts as passed when a test in it was skipped or is still to do. This also holds when the skipped test belongs to another requirement. The proof names the tests that did not run on its error output; a build run does not keep that line and shows only the file name.

A run whose saved requirement names an agent that is no producer stops with a message that names the agent, instead of ending in an internal error.

What does not work for web tests yet:

- A failed vitest test reaches the author by its file name only; Python failures also carry the error text.
- When new code leaves a Python test failing exactly as before, the tests go back to the test writer. For web tests this does not happen: the run stops and asks a person.
- A test file that already holds tests of other requirements cannot be extended, because every test in a proposed file must carry the requirement being built.
- A test that is expected to fail, or that is never reached because it stands in an empty loop or behind a condition, is recognised only by the way it is written, not by the green check.
