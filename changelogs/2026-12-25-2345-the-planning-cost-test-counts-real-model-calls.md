---
title: "The planning cost test counts real model calls"
date: "2026-12-25"
time: "23:45"
type: manual
components:
  - decision_kernel
summary: "Repairs a planning run test that was red on main after two changes were merged together."
description: "DK-900b-2. The planning run test double records a call where a provider family's author runs, not at run_assignment. No product code changes."
breaking: false
---

## Entry

The test that a step over its token allowance stops the run before a model is called failed on main. The product was right: no provider was called. The test counted the call one level above the allowance check, so a refused step looked like a call. It now counts where the provider's author runs.
