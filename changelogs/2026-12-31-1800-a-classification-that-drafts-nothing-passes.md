---
title: "A planning run no longer stops on an add-or-extend field that means nothing"
date: "2026-12-31"
time: "18:00"
type: manual
components:
  - decision_kernel
summary: "When the product-truth classification asks for no artifact, its add-or-extend fields are no longer judged, so the planning run goes on."
description: "DK-900d-1-ix."
breaking: false
---

## Entry

The classification step of a planning run says whether a stored product-truth artifact is extended. When it asks for no artifact at all (outcome `none`), that statement means nothing, but the answer was still refused if it said "extend" and named nothing. The run then stopped and had to be continued by hand.

Those two fields are now judged only when something is to be drafted. Then they are judged as before. All other checks of the answer are unchanged.
