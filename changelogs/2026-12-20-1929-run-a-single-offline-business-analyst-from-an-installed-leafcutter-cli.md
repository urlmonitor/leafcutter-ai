---
title: Run a single offline business analyst from an installed Leafcutter CLI
date: "2026-12-20"
time: "19:29"
type: manual
components:
  - decision_kernel
  - build_pipeline
summary: A consumer can submit a supplied assignment and review separate L2 and L3 proposals without a graph service or model credentials.
description: "Fast-lane build of DK-700e-2 (branch fast-lane/dk-700e-2). Built acceptance criteria: DK-700a-1, DK-700a-2, DK-700a-2-i, DK-700a-3, DK-700a-4, DK-700e-1, DK-700f-2, DK-700e-2, DK-700e-2-i. Files modified: kernel/standalone_agent/__init__.py, kernel/standalone_agent/ba_scripted.py, kernel/standalone_agent/cli.py, kernel/standalone_agent/errors.py, kernel/standalone_agent/flow_resolution.py, kernel/standalone_agent/invocation.py, kernel/standalone_agent/mock_data.py, kernel/standalone_agent/output.py, kernel/standalone_agent/parent_lookup.py, kernel/standalone_agent/paths.py, kernel/standalone_agent/providers.py, kernel/standalone_agent/read_budget.py, kernel/standalone_agent/runner.py, kernel/standalone_agent/schemas.py, templates/bin/requirements-standalone-agent.txt, scripts/build_phases_standalone_agent.py, templates/bin/leafcutter, templates/bin/leafcutter.cmd, unit_tests/standalone_agent/test_standalone_agent_cli.py, config/package_boundary.json, eval/standalone-agent/README.md, scripts/build.py, scripts/build_phases.py."
breaking: false
---

## Entry


Install the dependencies from `.leafcutter/requirements-standalone-agent.txt` in a virtual environment and add `.leafcutter/bin` to PATH. From a consumer with the supplied assignment and source files, run

```sh
leafcutter agent run business-analyst --provider scripted --input assignment.json --output ./results
```

The command validates the supplied references, isolates provider usage and checks the staged YAML before publication. Review the proposed files separately from the canonical store. The scripted backend exercises installation and the invocation contract. Live providers remain separate work.

The nine selected behaviors have direct tests. Five records meet the completion rules. DK-700a-1 through DK-700a-4 remain in progress until their child criteria are independently proven, including live execution and recovery.
