---
title: "A planning request that needs no product-truth artifact runs through without a flow"
date: "2026-12-29"
time: "10:00"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "A planning request with no product-truth stage and no named flow no longer stops when the stages are chosen: the business analyst decomposes the one feature, and the run goes on to its end."
description: "Builds DK-900d-1-iii on top of DK-900d-1-ii. Two real planning runs stopped by the old rule can be continued after the install is updated."
breaking: false
---

## Entry

**A request without a flow is planned (DK-900d-1-iii).** A behavioral or strategic request whose plan holds no product-truth stage and that names no flow used to stop with `analyst_needs_a_flow`. The business analyst is now asked with the one feature alone and told how many more L2 it takes. A full feature does not stop the run: new requirements can go below a stored L2 that is not done. A project without a product-truth store is not stopped either. A request that plans mock data or a mockup but no flow still stops, and the checks of a named flow are unchanged.

**Stopped runs.** The two planning runs that stopped at the choice of stages with `analyst_needs_a_flow` can be continued after the install is updated. Request triage and classification are not paid again.
