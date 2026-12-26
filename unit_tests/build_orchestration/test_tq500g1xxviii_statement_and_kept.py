"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxviii_statement_and_kept.py
GOAL: Tests for TQ-500g-1-xxviii: the gate's ``finish`` step says openly that it runs deliberately
    weakened copies of the code, and keeps the reply and the prepared versions for review.
BUSINESS CONTEXT: With the reply in a file, a check that reads the command no longer sees the
    altered code. Whoever reads the command, the log or the result is told what runs and where to
    read it. Every test runs the production command line on a real git repo and AC store.
ARCHITECTURE: Helpers in ``_tq500g1xxviii_fixtures.py``; the tests are the AC's six test_spec entries.
"""

from __future__ import annotations

import json
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f
import unit_tests.build_orchestration._tq500g1xxviii_fixtures as h

HANG = f.TREE_SOURCE + '    if "wv-one" in source:\n        import time\n        time.sleep(300)\n'
# A platform warning line (CRLF, non-ASCII) before a refusing reply: kept byte for byte or not at all.
REFUSED = ("Warnung: Plattform-Hinweis \u00fcber die L\u00e4nge\r\n"
           '{"status": "failed", "blocker_summary": "no versions", "anomalies": []}\r\n').encode("utf-8")
W1_ALTERED = h.altered(x.FIX_SRC, f.REPLACEMENTS[f.W1])
LATER_NOTE = "\n# changed again before the second round\n"
ENDINGS = {  # ending: (covering test keywords, --limit-seconds)
    "pass": ({}, None),
    "survivor": ({"asserts": f.WEAK}, None),
    "timed_out": ({"before": HANG}, 30),
    "refused": ({}, None),
}


def _ending_box(root: Path, ending: str) -> tuple[x.XSandbox, bytes, int | None]:
    """The sandbox, reply bytes and limit that make ``finish`` end in *ending*."""
    covering, limit = ENDINGS[ending]
    sb = f.build(root, covering=f.covering_file(**covering))
    h.blind_to_global_ignores(sb)
    return sb, REFUSED if ending == "refused" else f.reply(f.W1).encode("utf-8"), limit


def _assert_ended(ending: str, proc, out: dict) -> None:
    """Control: the run really ended in *ending*."""
    wanted = {"pass": (0, "passed"), "survivor": (1, "refused"), "timed_out": (1, "timed_out"),
              "refused": (1, "refused")}[ending]
    assert (proc.returncode, out.get("outcome")) == wanted, (ending, proc.returncode, out)
    if ending == "survivor":
        assert out["verdict"]["survivors"], out["verdict"]
    if ending == "refused":
        assert out["stopped_at"] == "write" and out["verdict"] is None, out


def test_only_the_exact_statement_is_accepted(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: discrimination
    # must_catch: finish accepts any --statement text
    bad = {"shortened": "runs deliberately weakened copies of the code",
           "trailing word": h.STATEMENT + " quietly", "empty": ""}
    sb = f.build(tmp_path / "refused")
    for label, text in bad.items():
        proc = h.finish_raw(sb, stdin=f.reply(f.W1).encode("utf-8"), statement=text)
        said = " ".join((proc.stdout + proc.stderr).split())
        if label == "trailing word":  # an echo of the refused text must not count as naming the accepted one
            said = said.replace(text, "")
        assert proc.returncode != 0, (label, proc.stdout)
        assert h.STATEMENT in said, (label, said[-600:])
        for made in (sb.git_dir / "leafcutter" / "work", sb.git_dir / "leafcutter" / "wrong-version-runs",
                     sb.work / ".leafcutter"):
            assert not made.exists(), f"{label}: something ran before the refusal: {made}"

    for label, covering, code in (("pass", f.STRONG, 0), ("survivor", f.WEAK, 1)):
        seen = []
        for name, statement in (("with", h.STATEMENT), ("without", None)):
            box = f.build(tmp_path / f"{label}-{name}", covering=f.covering_file(asserts=covering))
            proc, out = h.finish(box, stdin=f.reply(f.W1).encode("utf-8"), statement=statement)
            assert proc.returncode == code and out["gate_passed"] is (code == 0), (label, name, out)
            rows = sorted((r["test"], r["wrong_version"], r["result"]) for r in out["verdict"]["results"])
            seen.append((rows, len(out["verdict"]["survivors"])))
        assert seen[0] == seen[1] and seen[0][0], (label, seen)


def test_first_error_line_and_result_carry_the_statement_also_when_refused(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: discrimination
    # must_catch: the statement line is written only after the input has been accepted
    # must_catch: the answer returned when the writer stopped has no statement key
    good = f.reply(f.W1).encode("utf-8")
    cases: dict[str, dict[str, bytes | Path]] = {"passing": {"stdin": good}, "unreadable reply": {"stdin": b"not a reply at all"},
             "missing reply file": {"reply": tmp_path / "no such reply.json"}}
    for label, kw in cases.items():
        sb = f.build(tmp_path / label.replace(" ", "-"))
        proc, out = h.finish(sb, statement=h.STATEMENT, **kw)
        assert proc.returncode == (0 if label == "passing" else 1), (label, out)
        lines = proc.stderr.splitlines()
        assert lines and h.STATEMENT in lines[0], (label, lines[:3])
        assert out.get("statement") == h.STATEMENT, (label, sorted(out), out.get("statement"))

    sb = f.build(tmp_path / "bad-statement")
    proc = h.finish_raw(sb, stdin=good, statement="runs the gate")
    lines = proc.stderr.splitlines()
    assert proc.returncode != 0 and lines and h.STATEMENT in lines[0], (proc.returncode, lines[:3])


def test_result_names_each_wrong_version_its_file_and_where_to_read_it(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: criterion
    sb = h.build_bo(tmp_path)
    repls = h.bo_replacements()
    path = h.reply_file(sb, ac_ids=h.BO_ID)
    path.write_bytes(g.reply_text([ix.prep(n, r) for n, r in repls.items()]).encode("utf-8"))

    proc, out = h.finish(sb, reply=path, ac_ids=h.BO_ID)

    assert proc.returncode == 0 and out["gate_passed"] is True, out
    listed = out.get("prepared_versions")
    assert isinstance(listed, list), f"the answer has no prepared_versions: {sorted(out)}"
    assert sorted(v["name"] for v in listed) == sorted(repls) and len(listed) == 16, listed
    assert h.ACCOUNT in [v["name"] for v in listed], listed
    for version in listed:
        assert version["files"] == [h.BO_FILE], version
        assert isinstance(version["source"], str) and version["source"], version
    h.existing(h.kept(out)["reply"])
    h.holding(h.kept(out)["versions"], [h.altered(h.BO_FIX, r) for r in repls.values()])
    new_keys = {key: out[key] for key in ("statement", "prepared_versions", "kept")}
    assert h.MARK not in json.dumps(new_keys), f"the new keys carry replacement text: {new_keys}"
    rows = [r for r in out["verdict"]["results"] if r["wrong_version"] in repls]
    assert {r["wrong_version"] for r in rows} == set(repls), rows
    for row in rows:  # TQ-500g-1-xv: every row shows the old and new text
        path_, old, new = repls[row["wrong_version"]]
        assert row["replacements"] == [{"path": path_, "old": old, "new": new}], row


def test_reply_and_versions_remain_after_every_ending_and_a_later_round(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: discrimination
    # must_catch: the prepared copies are deleted after a passing verdict
    # must_catch: the reply is kept only after it has been parsed successfully
    # must_catch: each round writes its manifest and copies at the one current place again (history/)
    runs = [(ending, "file") for ending in ENDINGS] + [("refused", "stdin")]
    for ending, route in runs:
        sb, data, limit = _ending_box(tmp_path / f"{ending}-{route}", ending)
        if route == "file":
            path = h.reply_file(sb)
            path.write_bytes(data)
            proc, out = h.finish(sb, reply=path, limit=limit)
        else:
            proc, out = h.finish(sb, stdin=data, limit=limit)
        _assert_ended(ending, proc, out)
        first_reply = h.existing(h.kept(out)["reply"])
        assert first_reply.read_bytes() == data, (ending, route, "the reply is not kept as received")
        if ending == "refused":
            assert h.kept(out)["versions"] is None, (ending, out["kept"])
            first_versions = {}
        else:
            first_versions = h.holding(h.kept(out)["versions"], [W1_ALTERED])
            named = [(v["name"], v["files"]) for v in out["prepared_versions"]]
            assert named == [(f.W1, ["refresh_config.py"])], (ending, named)

        f.write(sb.work / "refresh_config.py", x.FIX_SRC + LATER_NOTE)  # the next round's versions differ
        second = f.reply(f.W1).encode("utf-8") + b"\n"
        if route == "file":
            path = h.reply_file(sb)
            path.write_bytes(second)
            _proc2, out2 = h.finish(sb, reply=path, limit=limit)
        else:
            _proc2, out2 = h.finish(sb, stdin=second, limit=limit)

        assert h.existing(h.kept(out2)["reply"]).read_bytes() == second, (ending, route)
        later = h.altered(x.FIX_SRC + LATER_NOTE, f.REPLACEMENTS[f.W1])
        h.holding(h.kept(out2)["versions"], [later])
        assert first_reply.read_bytes() == data, (ending, route, "the later round changed the first reply")
        h.unchanged(first_versions)


def test_nothing_kept_appears_in_the_change_status(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: criterion
    for ending in ENDINGS:
        sb, data, limit = _ending_box(tmp_path / ending, ending)
        before = gitfx.run_git(h.STATUS, cwd=sb.work)
        added_before = gitfx.run_git(h.ADD_DRY, cwd=sb.work)

        proc, out = h.finish(sb, stdin=data, limit=limit)

        _assert_ended(ending, proc, out)
        files = [h.existing(h.kept(out)["reply"])]
        if ending != "refused":
            files += list(h.version_files(h.kept(out)["versions"]))
        assert gitfx.run_git(h.STATUS, cwd=sb.work) == before, f"{ending}: the change status differs"
        added = gitfx.run_git(h.ADD_DRY, cwd=sb.work)
        assert added == added_before, f"{ending}: git add -A would now take {added}"
        assert not [p for p in files if p.name in added], (ending, added)


def test_finish_cli_with_statement_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxviii
    # angle: reachability
    sb = x.build(tmp_path)
    path = h.reply_file(sb)
    path.write_bytes(g.reply_text().encode("utf-8"))

    proc, out = h.finish(sb, reply=path, statement=h.STATEMENT)

    assert proc.returncode == 0 and out["gate_passed"] is True, (proc.returncode, out)
    assert h.STATEMENT in proc.stderr.splitlines()[0], proc.stderr.splitlines()[:3]
    assert out.get("statement") == h.STATEMENT, sorted(out)
