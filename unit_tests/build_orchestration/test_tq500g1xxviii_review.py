"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxviii_review.py
GOAL: Tests for four review findings on TQ-500g-1-xxviii: a failed or impossible keeping of the reply
    or the prepared versions is stated in ``kept.error`` and never passes, importing the gate stays
    light, and nothing prepared means ``kept.versions`` is null.
BUSINESS CONTEXT: What the gate keeps is the only way to review the weakened copies, so a pass without
    them would hide what ran. Failures are provoked in the real production command line.
ARCHITECTURE: Helpers in ``_tq500g1xxviii_fixtures.py``; failures are injected by a sitecustomize hook.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f
import unit_tests.build_orchestration._tq500g1xxviii_fixtures as h

COPY_FAILS = '''\
import os
import shutil
import sys

if any(os.path.basename(a) == "wrong_version_gate.py" for a in getattr(sys, "orig_argv", [])[1:]):
    def _no_copy(src, dst, *args, **kwargs):
        os.makedirs(dst, exist_ok=True)
        open(os.path.join(dst, "half-copied"), "w").close()
        with open(@LOG@, "a", encoding="utf-8") as fh:
            fh.write("copy failed\\n")
        raise OSError("wv-no-space-left")

    shutil.copytree = _no_copy
'''
NO_YAML = '''\
import sys


class _NoYaml:
    def find_spec(self, name, path=None, target=None):
        if name == "yaml" or name.startswith("yaml."):
            raise ModuleNotFoundError("No module named 'yaml'", name="yaml")
        return None


sys.meta_path.insert(0, _NoYaml())
'''
IMPORT_PROBE = '''\
import json
import sys

sys.path.insert(0, sys.argv[1])
path_before, modules_before = list(sys.path), set(sys.modules)
import wrong_version_gate

loaded = sorted(m for m in set(sys.modules) - modules_before if m == "yaml" or m.split(".")[-1] == "done_proof")
print(json.dumps({"loaded": loaded, "path_before": path_before, "path_after": sys.path}))
'''


def test_failed_copy_of_the_prepared_versions_refuses_and_still_names_them(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: discrimination
    # must_catch: the gate passes although the prepared versions could not be copied
    sb = f.build(tmp_path, versions=(f.W1, f.W2))
    log = tmp_path / "copy.log"
    env = f.hook_env(tmp_path / "hooks", COPY_FAILS.replace("@LOG@", repr(str(log))))

    proc, out, _elapsed = f.run_finish(sb, f.reply(f.W1, f.W2), env_extra=env)

    assert log.is_file(), "control: the injected copy failure was never reached"
    assert proc.returncode == 1 and out["gate_passed"] is False, (proc.returncode, out)
    assert out["outcome"] == "refused", out
    named = sorted((v["name"], v["files"]) for v in out["prepared_versions"])
    assert named == sorted([(f.W1, ["refresh_config.py"]), (f.W2, ["settings.py"])]), out["prepared_versions"]
    assert out["kept"]["versions"] is None, out["kept"]
    assert "wv-no-space-left" in (out["kept"].get("error") or ""), out["kept"]
    round_dir = h.existing(out["kept"]["reply"]).parent
    assert [p.name for p in round_dir.iterdir()] == ["reply.json"], sorted(p.name for p in round_dir.rglob("*"))


def test_kept_place_that_cannot_be_written_is_refused_with_the_reason(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: failure
    sb = f.build(tmp_path)
    f.write(sb.git_dir / "leafcutter" / "kept", "a file where the folder belongs\n")

    proc, out, _elapsed = f.run_finish(sb, f.reply(f.W1))

    assert proc.returncode == 1 and out["gate_passed"] is False and out["outcome"] == "refused", out
    assert out["kept"]["reply"] is None and out["kept"]["versions"] is None, out["kept"]
    reason = out["kept"].get("error")
    assert isinstance(reason, str) and reason.strip(), f"no reason is stated: {out['kept']}"


def test_importing_the_gate_loads_no_yaml_and_leaves_the_path(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: boundary
    cmd = [sys.executable, "-c", IMPORT_PROBE, str(g.GATE.parent)]
    proc = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, timeout=120, env=x.env(), check=False)

    out = ix.parse_one_json(proc, "import probe")
    assert out["loaded"] == [], f"importing the gate loads {out['loaded']}"
    assert out["path_after"] == out["path_before"], [p for p in out["path_after"] if p not in out["path_before"]]


def test_without_pyyaml_the_command_still_answers_with_the_statement(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: failure
    sb = f.build(tmp_path)
    env = f.hook_env(tmp_path / "hooks", NO_YAML)

    proc, out, _elapsed = f.run_finish(sb, f.reply(f.W1), env_extra=env)

    assert out.get("statement") == h.STATEMENT, out
    assert proc.returncode == (0 if out["gate_passed"] else 1), (proc.returncode, out)


def test_nothing_prepared_means_no_kept_versions(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: boundary
    sb = x.build(tmp_path)
    gitfx.write_ac_yaml(sb.ac_root, ix.AC_ID, [{"name": x.E1, "angle": "discrimination"}])

    proc, out = g.run_finish(sb, "")

    assert proc.returncode == 0 and out["gate_passed"] is True, (proc.returncode, out)
    assert out["prepared_versions"] == [], out["prepared_versions"]
    assert out["kept"]["versions"] is None, out["kept"]
    assert "error" in out["kept"] and out["kept"]["error"] is None, out["kept"]
