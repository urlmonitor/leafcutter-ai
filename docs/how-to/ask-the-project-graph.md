---
title: "How to ask the project graph a relationship question"
description: "Find out with one command which tests cover a requirement, which ADRs a component has, what depends on a requirement and what sits below it, and read how current the answer is."
type: how-to
status: active
created: 2026-12-23
last_updated: 2026-12-23
components:
  - knowledge_management
related_docs:
  - docs/how-to/run-knowledge-retrieval.md
  - docs/reference/knowledge-retrieval-answers.md
  - docs/architecture/adrs/ADR-062-standalone-knowledge-retrieval.md
---

# How to ask the project graph a relationship question

One command answers the four common questions about how project records connect, without a request file.

## Prerequisites

- `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` in the nearest `.env` file in or above the checkout. No shell
  variable has to be set.
- The Python packages: `python -m pip install -r knowledge/requirements-neo4j.txt "pydantic>=2,<3"`.

## Step 1 - Ask

From the package checkout:

```sh
python -m knowledge ask tests KM-400b-2-i
python -m knowledge ask adrs knowledge_management
python -m knowledge ask dependents KM-400b-2
python -m knowledge ask tree KM-400b
```

In a project that has the package installed, run `<output root>/scripts/graph_ask.py` with the same words instead. The
`graph-query` skill tells agents when to use it.

Without further options the answer is about the leafcutter package. For another project's own graph add
`--repository-id NAME` and `--root CHECKOUT`.

## Step 2 - Read the last lines

- `Graph:` names the repository and the project version behind the answer, compared with the local `origin/main`. It
  never fetches. Unmerged work is not included.
- `INCOMPLETE:` means records are missing from the list.
- `(declared, but not in the graph)` marks a declared test the graph holds no record of, such as a TypeScript test.
- An ADR or requirement that is not in force shows its status, for example `[draft]`.

## Give the package's specialists the question

The specialists whose work needs it, such as `business-analyst` or `python-coder`, find the `graph-query` skill in
their own instructions, but only where all three graph settings are found. This is decided when the package is
installed or rebuilt. After you add or remove the settings, rebuild from the project folder:

```sh
python <package folder>/scripts/build.py --target-dir .
```

The build output confirms the result in one line. The second one names what is missing:

```text
graph questions: offered to the specialists (graph-query). Rebuild after removing the graph settings.
graph questions: NOT offered to the specialists (graph-query): not found: NEO4J_PASSWORD. Rebuild after adding the graph settings.
```

The build does not contact the graph. Settings that are present do not prove that the graph can be reached; ask one
question to find out.

Keep the package folder directly inside the project folder. The build also works with a package stored elsewhere, and
then offers the questions too, but `graph_ask.py` does not find the package there and answers nothing.

## Verification

The exit code says what happened: 0 answered (also when none is declared), 1 the record is not in the graph or of the
wrong kind, 2 no answer was possible.

## Troubleshooting

1. **Settings are missing or refused** → check the three entries in the `.env` file named in the message.
2. **The certificate is refused on Windows** → install `certifi` from the requirements file. Connections to a hosted
   graph (`neo4j+s`, `bolt+s`) then also trust its public authorities; certificate and host name are still checked.
   Setting `SSL_CERT_FILE` or `SSL_CERT_DIR` turns this addition off and uses your own choice.
3. **No published generation** → check the last run of the knowledge-sync workflow, or the `--repository-id`.

## See Also

- [How to run standalone knowledge indexing and retrieval](run-knowledge-retrieval.md) for every other question.
- [Knowledge retrieval answers](../reference/knowledge-retrieval-answers.md)
- [ADR-062](../architecture/adrs/ADR-062-standalone-knowledge-retrieval.md)
