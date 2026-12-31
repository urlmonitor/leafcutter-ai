"""Shared harness for the KM-400g ask tests (no tests live here).

The real ``knowledge.__main__.main`` runs with real argv, the real configuration, service, request
validation and population walk. Only the database adapter class is replaced, by an in-memory store
that answers each registered operation from the records' own declared fields.
"""

import subprocess
import sys

from knowledge.contracts import Entity, ProjectionSnapshot, SourceReference

# Stands in for the password; the tests assert that it never appears in any output.
LEAK_MARKER = "never-print-this-text"
SHA = "a" * 40
SETTINGS = {
    "LEAFCUTTER_NEO4J_URI": "neo4j+s://abc12345.databases.neo4j.io",
    "LEAFCUTTER_NEO4J_USERNAME": "reader",
    "LEAFCUTTER_NEO4J_PASSWORD": LEAK_MARKER,
}


def record(ident, kind="AcceptanceCriterion", title=None, **properties):
    """One stored record; ``sha`` is filled in by the store."""
    return {"canonical_id": ident, "kind": kind, "title": title or f"Title of {ident}",
            "properties": properties}


def requirement(ident, level, parent=None, children=False, **properties):
    return record(ident, level=level, structural_parent=parent, has_children=children,
                  work_status=properties.pop("work_status", "todo"), **properties)


def family():
    """A goal with three levels below it, plus one record of every other relationship."""
    return [
        requirement("G-1", "L0", children=True, work_status="in_progress"),
        requirement("G-1a", "L1", "G-1", children=True),
        requirement("G-1a-1", "L2", "G-1a", children=True, work_status="done",
                    covered_by=["tests/test_one.py", "tests/test_two.py"]),
        requirement("G-1a-1-i", "L3", "G-1a-1", depends_on=["G-1a-1"]),
        requirement("G-1b", "L1", "G-1"),
        requirement("G-2", "L0", depends_on=["G-1a-1"]),
        record("tests/test_one.py", "Test"),
        record("tests/test_two.py", "Test"),
        record("tests/test_unrelated.py", "Test"),
        record("shop_cart", "Component"),
        record("ADR-007-carts", "ADR", "ADR-007: Carts are immutable", components=["shop_cart"]),
        record("ADR-008-other", "ADR", components=["other"]),
    ]


class Store:
    """In-memory replacement for the Neo4j adapter, one instance per command run."""

    def __init__(self, records, sha=SHA, published=True, on_query=None):
        self.records, self.sha, self.published, self.on_query = records, sha, published, on_query
        self.queries = []
        self.closed = False

    def _snapshot(self, sha):
        return ProjectionSnapshot(repository_id="leafcutter", source_sha=sha, generation_id="g-" + sha[:8])

    async def active(self, repository_id):
        return self._snapshot(self.sha) if self.published and repository_id == "leafcutter" else None

    async def get_revision(self, repository_id, sha):
        return self._snapshot(sha)

    async def get_generation(self, repository_id, generation_id):
        return self._snapshot(self.sha)

    def _entity(self, item, sha):
        return Entity(canonical_id=item["canonical_id"], kind=item["kind"], title=item["title"],
                      properties=item["properties"],
                      source=SourceReference(repository_id="leafcutter", source_sha=sha, path="docs/x.yaml"))

    async def query(self, repository_id, generation_id, operation, arguments, limit):
        self.queries.append((operation, generation_id))
        ids = arguments.get("entity_ids") or [arguments.get("component_id")]
        by_id = {item["canonical_id"]: item for item in self.records}
        seeds = [by_id[i] for i in ids if i in by_id]
        covered = {path for seed in seeds for path in seed["properties"].get("covered_by", [])}
        rules = {
            "get_entities": lambda i: i["canonical_id"] in ids,
            "_get_ac_children": lambda i: i["properties"].get("structural_parent") in ids,
            "get_related_tests": lambda i: i["kind"] == "Test" and i["canonical_id"] in covered,
            "get_relevant_adrs": lambda i: i["kind"] == "ADR" and set(ids) & set(i["properties"].get("components", [])),
            "get_declared_dependents": lambda i: set(ids) & set(i["properties"].get("depends_on") or []),
        }
        found = sorted((i for i in self.records if rules[operation](i)), key=lambda i: i["canonical_id"])
        sha = next(s for s in (self.sha, SHA) if generation_id == "g-" + s[:8])
        if self.on_query:
            self.on_query(self)
        return [self._entity(item, sha) for item in found[:limit]]

    async def neighbors(self, *args):
        return [], []

    async def close(self):
        self.closed = True


def ask(monkeypatch, capsys, store, *argv, root, settings=SETTINGS, backend=None):
    """Run ``python -m knowledge ask ...`` in-process; return (code, stdout, stderr)."""
    import knowledge.__main__ as cli
    import knowledge.adapters.neo4j_backend as adapter

    for name in ("URI", "USERNAME", "PASSWORD", "DATABASE"):
        monkeypatch.delenv("LEAFCUTTER_NEO4J_" + name, raising=False)
        monkeypatch.delenv("NEO4J_" + name, raising=False)
    monkeypatch.delenv("LEAFCUTTER_ENV_FILE", raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    (root / ".env").write_text("", encoding="utf-8")  # stops the upward search for real credentials
    monkeypatch.setattr(adapter, "Neo4jBackend", backend or (lambda *args, **kwargs: store))
    monkeypatch.setattr(sys, "argv", ["knowledge", "ask", *argv, "--root", str(root)])
    code = cli.main()
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def identities(text, store):
    """Known record identities that start a line of the answer, in printed order."""
    known = {item["canonical_id"] for item in store.records}
    return [line.split()[0] for line in text.splitlines()
            if line.startswith("  ") and line.split() and line.split()[0] in known]


def git(root, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(root), *args],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def repository(root, commits=1):
    """A real git repository whose origin/main is the last of ``commits``; returns all SHAs."""
    git(root, "init", "-q", "-b", "main")
    shas = [commit(root, str(n)) for n in range(commits)]
    git(root, "update-ref", "refs/remotes/origin/main", shas[-1])
    return shas


def commit(root, name):
    git(root, "commit", "-q", "--allow-empty", "-m", name)
    return git(root, "rev-parse", "HEAD")
