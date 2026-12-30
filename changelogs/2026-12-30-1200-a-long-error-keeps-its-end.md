---
title: "A long error text of a failing test keeps its end"
date: "2026-12-30"
time: "12:00"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "The fast lane's checks show the start and the end of a long error, and the build run's question names why the first test failed."
description: "BO-2400a-4-vi. Error texts are shortened in the middle with a mark instead of at the end. The question after a second failed green check gives the first failing test's error. The failure signature masks a random temp folder name without a digit when it follows a '-' prefix."
breaking: false
---

## Entry

When the red or green check of the fast lane gives an error text that is too long, it now keeps the start and the end and marks how much was left out between them. The reason often stands in the last line, and before it was cut off. The question a build run asks after a second failed green check now holds the error of the first failing test. The same failure in two runs is also recognised as the same when a random folder name directly in the temp folder holds no digit and follows a prefix that ends in `-`. A random name without a digit after another prefix, or deeper in the temp folder, can still change the signature.
