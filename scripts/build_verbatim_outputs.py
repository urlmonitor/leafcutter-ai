"""
MODULE: build_verbatim_outputs
GOAL: Record output hashes for installed settings and private command launchers.
BUSINESS CONTEXT: BP-100k-5 and DK-700e-1 require reproducible consumer installs.
ARCHITECTURE: Check the real pre-shim destinations and pass source bytes and
    canonical output paths to the same manifest writer used for rendered files.
"""
from collections.abc import Callable
from pathlib import Path


def record_verbatim_outputs(
    templates_dir: Path,
    output_root: Path,
    target_root: Path,
    add: Callable[[Path, Path, bytes], None],
) -> None:
    """Track only deployed files, including when a fixture builds selected phases."""
    # The settings shim is installed after the manifest is written. Check the
    # private copy now and record its eventual canonical path (BP-100k-5).
    settings_tpl = templates_dir / "settings.json"
    settings_output_root_path = output_root / "settings.json"
    if settings_tpl.is_file() and settings_output_root_path.exists():
        add(
            settings_tpl,
            target_root / ".claude" / "settings.json",
            settings_tpl.read_bytes(),
        )

    # Standalone commands are copied byte-for-byte into the private bin directory.
    # A fixture that deploys only selected phases has no launcher to track.
    for launcher in ("leafcutter", "leafcutter.cmd"):
        source = templates_dir / "bin" / launcher
        destination = output_root / "bin" / launcher
        if source.is_file() and destination.is_file():
            add(source, destination, source.read_bytes())


# DECISION HISTORY
# 2026-12-20 [DK-700e-1] Separate byte copies from template rendering.
