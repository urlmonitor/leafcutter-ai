# Standalone specialist evaluation inputs

This synthetic case exercises a single installed business analyst. It isolates the plant detail and zero-stock notification scenarios from the Fern and Fig example at faf3050ca. The fixture-only parent approvals model a consumer that has already reviewed its goal and feature. They confer no approval on Leafcutter requirements.

Give the specialist a fresh copy of the consumer directory only. Keep cases.json and expected outside every role's search roots. The manifest hashes are SHA-256 over UTF-8 text with LF endings. The input folder contains project data and a limited case index. The installed package must provide the runtime, schemas, scoped role and tools.

For EVAL-A supply the assignment and all required context. For EVAL-B resolve the mandatory paths and exercise the named variants without starting a specialist. For EVAL-C run the same pattern request with each listed grant and budget. For EVAL-D compare all four strategies on fresh copies of the same inputs. Permit reads of the consumer only when retrieval is enabled. Keep the answer paths and score separate. EVAL-G interrupts a two-file run. EVAL-M installs into an unrelated project.

The expected ACs illustrate the reconciled records. Score the semantics and graph of links, allowing equivalent wording and IDs. A fixture check validates the examples. It does not show that an agent ran or the package was installed.

## Run the offline case

Build Leafcutter into a fresh copy of the consumer directory. From that copy, activate a Python 3.11+ virtual environment and run the following in PowerShell.

```powershell
python -m pip install -r .leafcutter/requirements-standalone-agent.txt
$env:PATH = "$PWD\.leafcutter\bin;$env:PATH"
leafcutter agent run business-analyst --provider scripted --input assignment.json --output ./results
```

On POSIX, add `.leafcutter/bin` to PATH or run `.leafcutter/bin/leafcutter` directly. The command writes a JSON receipt to stdout and diagnostics to stderr. Review the two YAML proposals under `results` against `expected/baseline.json` in the original evaluation directory. Choose an unused destination for repeat runs. Existing files are preserved.

This case measures the wrapper and packaging. The scripted backend reads the supplied scenarios without contacting a model. The offline case never invokes a model. Context preparation and retrieval are outside this case.

## Run one live BA with Claude Code

This separate DK-700a-2-ii case uses a signed-in Claude Code installation on PATH.
Run it only with permission to send the installed role, goal, L1 title and criteria,
selected node descriptions and associated mock entities to Claude. The call may incur charges.
Use the same consumer and environment as above and choose a fresh output directory.

```sh
leafcutter agent run business-analyst --provider claude --input assignment.json --output ./live-results
```

Claude writes the title and Given/When/Then clauses for each selected step and branch.
It sees neither the scripted scenarios nor the reference answers. Leafcutter assigns
IDs, links each branch to its step, validates all the proposals and returns one JSON
receipt. Model usage appears on stderr. The host runs without tools in a temporary
directory. The runner enforces the time limit and rejects an over-budget result
after receiving usage. The token check is not a spending cap.

Check the two proposals against `expected/baseline.json` and the supplied catalog.
Confirm that an available plant can be added to the cart and that the sold-out
alternative replaces the purchase button. Leave the consumer AC store unchanged.
Record live evidence separately. A failed host emits an error and never falls back
to the scripted provider. Codex is not implemented in this slice: `--provider codex`
is always refused, naming itself, independently of whether Claude Code is available.
