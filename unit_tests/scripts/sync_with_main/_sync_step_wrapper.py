"""
MODULE: unit_tests/scripts/sync_with_main/_sync_step_wrapper.py
GOAL: The git-wrapper fixture of the BO-4500d catch-up step tests: a ``git`` first on PATH that logs
    every argument vector and may blank or fail chosen calls. Split out of _sync_step_support.py
    (which re-exports every name here) to keep that module within the file-size limit.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


class Wrapper:
    """A git wrapper first on PATH: logs every argument vector, may fail/blank chosen calls.

    rules: list of {"sub": [subcommands], "has_any": [substrings of the joined argv], "action":
    "empty" | "fail" | "crash"}. Stub build/install commands on the same PATH log to stubs.log.
    """

    def __init__(self, tmp: Path, rules: list[dict] | None = None):
        self.dir = Path(tmp) / f"wrap-{len(list(Path(tmp).glob('wrap-*')))}"
        self.dir.mkdir(parents=True)
        self.log = self.dir / "calls.log"
        self.stubs = self.dir / "stubs.log"
        cfg = self.dir / "cfg.json"
        cfg.write_text(json.dumps({"log": str(self.log), "rules": rules or [], "git": shutil.which("git")}))
        src = f'''#!{sys.executable}
import json, os, sys
argv = sys.argv[1:]
cfg = json.load(open({str(cfg)!r}))
with open(cfg["log"], "a") as fh:
    fh.write(json.dumps(argv) + "\\n")
def sub(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-c", "-C", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a
    return ""
s = sub(argv)
joined = " ".join(argv)
for rule in cfg["rules"]:
    if s not in rule["sub"]:
        continue
    if rule.get("has_any") and not any(t in joined for t in rule["has_any"]):
        continue
    if rule["action"] == "empty":
        sys.exit(0)
    if rule["action"] == "fail":
        sys.stderr.write("fatal: simulated failure of git " + s + "\\n")
        sys.exit(128)
    if rule["action"] == "crash":
        sys.stderr.write("simulated internal failure\\n")
        sys.exit(139)
os.execv(cfg["git"], [cfg["git"]] + argv)
'''
        (self.dir / "git").write_text(src)
        (self.dir / "git").chmod(0o755)
        for name in ("build", "build.py", "make", "pip", "poetry", "uv", "pre-commit"):
            stub = self.dir / name
            stub.write_text(f"#!/bin/sh\necho \"{name} $@\" >> {self.stubs}\nexit 0\n")
            stub.chmod(0o755)

    def env(self) -> dict:
        return {"PATH": f"{self.dir}{os.pathsep}{os.environ.get('PATH', '')}"}

    def calls(self) -> list[list[str]]:
        if not self.log.is_file():
            return []
        return [json.loads(x) for x in self.log.read_text().splitlines() if x.strip()]

    @staticmethod
    def subcommand(argv: list[str]) -> str:
        i = 0
        while i < len(argv):
            if argv[i] in ("-c", "-C", "--git-dir", "--work-tree", "--namespace"):
                i += 2
            elif argv[i].startswith("-"):
                i += 1
            else:
                return argv[i]
        return ""

    def subs(self) -> list[str]:
        return [self.subcommand(c) for c in self.calls()]

    def stub_calls(self) -> list[str]:
        return self.stubs.read_text().splitlines() if self.stubs.is_file() else []


AUDIT_FLAGS = ["--numstat", "--name-only", "--name-status", "--raw", "--shortstat", "--stat"]
AUDIT_BLANK = [{"sub": ["diff", "diff-tree"], "has_any": AUDIT_FLAGS, "action": "empty"}]
AUDIT_FAIL = [{"sub": ["diff", "diff-tree"], "has_any": AUDIT_FLAGS, "action": "fail"}]
