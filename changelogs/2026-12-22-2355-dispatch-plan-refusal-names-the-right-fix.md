---
title: dispatch_plan refusal names the right fix
date: "2026-12-22"
time: "2355"
type: manual
components: 
  - build_orchestration
summary: "fast_lane.py dispatch_plan now labels a registered but off-roster craft capability_gap / add-capability instead of unresolvable_craft (BO-3500a-1-iii)."
description: "The dispatch plan's refusal used to report unresolvable_craft for every off-roster craft, telling the operator to fix a correct record. It now consults the agent registry like check_producibility does: a registered craft missing from the roster is capability_gap with remedy add-capability, an unknown name stays unresolvable_craft with remedy fix-record. The refusal gains a remedy field; compute_dispatch_plan and execute_dispatch_plan take an optional registry_path."
breaking: false
---

## Entry
