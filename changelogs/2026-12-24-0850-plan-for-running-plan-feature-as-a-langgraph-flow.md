---
title: "Plan for running plan-feature as a LangGraph flow and answering any waiting run"
date: "2026-12-24"
time: "08:50"
type: manual
components: 
  - ac_driven_dev
  - build_orchestration
  - ac_store
summary: "Requirements, flow, mock data and a mockup for plan-feature as a graph run that can stop anywhere, and for answering waiting runs."
description: "Planning only, no product code. Adds the ACD-2600, BO-4600 and ACS-1900 requirements and the plan-a-feature-langgraph flow with its mock data, mockup and schemas. ACD-1300d is retired as superseded."
breaking: false
---

## Entry

The plan for plan-feature as a LangGraph flow is now part of the project. It describes how a planning run can stop at any point without losing a draft or an answer (ACD-2600), how waiting questions and failures become visible in Atlas (BO-4600), and how drafts are placed in the project for review and committed as approved (ACS-1900).

The change adds requirements, one flow, its mock data, a mockup and schemas. It contains no product code, and none of the new requirements is approved for building yet. ACD-1300d is retired because DK-900e-2, DK-1000c-1 and BO-4600a together deliver its promise.
