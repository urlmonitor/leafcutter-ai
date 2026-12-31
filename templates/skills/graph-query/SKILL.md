---
allowed-tools: Bash
description: Which tests cover an AC, which ADRs govern a component, what depends on an AC, what sits below an AC -
  one command answers from the Neo4j project graph. Use when you need one of these connections, before searching files.
name: graph-query
portable: true
requires_access: neo4j
---

# Graph questions

Run from the project's top folder. No request file and no environment variables are needed.

```bash
python {{config.output_root}}/scripts/graph_ask.py tests KM-400g-1
python {{config.output_root}}/scripts/graph_ask.py adrs knowledge_management
python {{config.output_root}}/scripts/graph_ask.py dependents KM-400g-1
python {{config.output_root}}/scripts/graph_ask.py tree KM-400g
```

`tests`, `dependents` and `tree` take an AC id, `adrs` takes a component id. The default is the graph of the leafcutter
package itself. In any other project that default answers about leafcutter's records, even when an id looks the same:
add `--repository-id <name> --root .` for the graph this project publishes. If it publishes none, search the files.

## Reading the answer

- The last line names the repository and project version behind the answer. `OUTDATED` means the local main line
  is ahead: check the files for anything merged since. Work that is not merged is never in the graph.
- `INCOMPLETE` means records are missing from the list. Do not count or conclude from it.
- `tests` lists tests an AC declares, not whether they pass. `dependents` lists direct dependencies between ACs, not
  code that uses something.
- Exit code 0: answered, including "None declared". 1: the id is not in the graph or is the wrong kind of record.
  2: no answer; the message says why. Then search the files instead, and say that the graph was not available.

For a keyword search over local files use the `knowledge-query` skill.
