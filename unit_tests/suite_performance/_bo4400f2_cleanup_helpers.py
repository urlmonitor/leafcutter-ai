"""Shared helpers for the scratch clean-up tests (BO-4400f-2, BO-4400f-1).

Every session here is a REAL pytest subprocess that uses the repo's pytest.ini
and plugins on a synthetic project inside a private sandbox. HOME, USERPROFILE,
XDG_CACHE_HOME, PRE_COMMIT_HOME and TEMP/TMP/TMPDIR all point into that sandbox,
so the user's real scratch root and temp folder are never read or changed.
These files live here, not in unit_tests/build_orchestration/, because the
session guard there takes a repo-wide lock and makes parallel files queue.
The sandbox is removed after each use, for red tests too: the assertion messages
carry the evidence.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTEST_INI = REPO_ROOT / "pytest.ini"
LAYOUT_PREFIX = "leafcutter-shared-reference-layout-"
_DROPPED_ENV = ("PYTEST_", "LEAFCUTTER_", "COV_")
# Root ignores folder permissions, so nothing can block a removal on POSIX then.
IS_POSIX_ROOT = sys.platform != "win32" and os.geteuid() == 0

# A passing test whose run cannot remove its scratch item. Windows refuses to
# delete an open file. POSIX does not, but removing an item needs write access
# to the scratch root around it, and the clean-up may not change anything
# outside the item. The path comes from SANDBOX, so it is never the real root.
BLOCKED_REMOVAL = '''
import os
from pathlib import Path

HELD = []

def test_ok(tmp_path):
    held = tmp_path / "held.txt"
    held.write_text("x")
    if os.name == "nt":
        HELD.append(open(held))
    else:
        root = Path(os.environ["SANDBOX"]) / "home" / ".cache" / "leafcutter" / "scratch"
        assert root in tmp_path.parents, tmp_path
        root.chmod(0o500)
'''


def link_dir(link: Path, target: Path) -> None:
    """Create a junction (Windows, no privilege needed) or a symlink (POSIX)."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _force_remove(root: Path) -> None:
    if sys.platform != "win32":
        # Top down, so that a locked folder is open before it is listed.
        root.chmod(stat.S_IRWXU)
        for parent, folders, _files in os.walk(root):
            for name in folders:
                folder = Path(parent, name)
                if not folder.is_symlink():
                    folder.chmod(stat.S_IRWXU)

    def retry_writable(func, path, _exc):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)

    shutil.rmtree(root, onexc=retry_writable)


class Sandbox:
    """Redirected home, temp folder and project folders for real pytest runs."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.home = base / "home"
        self.cache = self.home / ".cache"
        self.temp = base / "systemtmp"
        self.scratch = self.cache / "leafcutter" / "scratch"
        for folder in (self.home, self.temp):
            folder.mkdir()

    def project(self, name: str, files: dict[str, str]) -> Path:
        """Create a project root holding ``files`` (relative name -> source)."""
        root = self.base / name
        # An empty config stops scratch.py's upward search at this project.
        (root / ".claude").mkdir(parents=True)
        (root / ".claude" / "skills_config.json").write_text("{}", encoding="utf-8")
        for relative, source in files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8")
        return root

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(_DROPPED_ENV)}
        return {
            **kept,
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "XDG_CACHE_HOME": str(self.cache),
            "PRE_COMMIT_HOME": str(self.cache / "pre-commit"),
            "TMPDIR": str(self.temp),
            "TEMP": str(self.temp),
            "TMP": str(self.temp),
            "SANDBOX": str(self.base),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": str(REPO_ROOT),
            **(extra or {}),
        }

    def pytest(
        self, project: Path, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        """Run pytest in ``project`` under the repo's ini; stderr joins stdout.

        ``--confcutdir`` matters: with an ini file elsewhere pytest would list
        every parent folder of the project, i.e. the whole real temp folder,
        which is slow and fails when another process removes an entry meanwhile.
        """
        argv = [
            sys.executable, "-m", "pytest", "-c", str(PYTEST_INI),
            "--rootdir", str(project), "--confcutdir", str(project),
            "-p", "no:cacheprovider", *args,
        ]
        return subprocess.run(  # noqa: S603
            argv, cwd=project, env=self.env(env), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", timeout=120, check=False,
        )

    def items(self) -> list[Path]:
        """Everything left in the redirected scratch root."""
        return sorted(self.scratch.iterdir()) if self.scratch.exists() else []

    def layouts(self) -> list[str]:
        """Run keys of the shared layouts left in the redirected temp folder."""
        return sorted(p.name[len(LAYOUT_PREFIX):] for p in self.temp.glob(LAYOUT_PREFIX + "*"))

    def add_layout(self, run_key: str) -> Path:
        """Put an artificial shared layout for ``run_key`` in the temp folder."""
        layout = self.temp / f"{LAYOUT_PREFIX}{run_key}"
        layout.mkdir()
        (layout / "content.txt").write_text(run_key, encoding="utf-8")
        return layout


@contextmanager
def sandbox() -> Iterator[Sandbox]:
    """Yield a fresh sandbox and remove all of it afterwards."""
    base = Path(tempfile.mkdtemp(prefix="bo4400f2c_")).resolve()
    try:
        yield Sandbox(base)
    finally:
        _force_remove(base)


def tree(root: Path) -> list[str]:
    """Relative paths of everything below ``root`` (for assertion messages)."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))
