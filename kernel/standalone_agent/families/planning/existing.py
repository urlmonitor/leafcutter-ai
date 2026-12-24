"""
MODULE: kernel.standalone_agent.families.planning.existing
GOAL: What an author is shown of the stored product-truth and the host app's design system, so
    that it extends what exists instead of authoring it again.
BUSINESS CONTEXT: DK-700a-5-x. The mockup author renders from the real sources
    docs/ui-context.md points to; a flow or screen being extended is sent as stored.
ARCHITECTURE: Admission only. Design files are sent only when they lie inside the granted
    read roots, are not protected and fit the size limit; the others are listed by name.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from kernel.standalone_agent.families.planning import guard, store
from kernel.standalone_agent.families.planning.case import Gathering

UI_CONTEXT = "docs/ui-context.md"
#: Most characters of renderings and design sources sent to the mockup author.
DESIGN_CHARS = 300_000


def component_flows(index: dict[str, Any], component: str) -> list[dict[str, Any]]:
    """The component's registered flows, without their content."""
    return [{key: item.get(key) for key in ("id", "title", "summary", "readiness")}
            for item in store.registered(index, "flow", component)]


def extended_flows(gathering: Gathering, upstream: dict[str, Any]) -> dict[str, Any]:
    """The stored flow the classification names, if it names one."""
    name = upstream.get("extends")
    if not name or not store.has_artifact(gathering.sources, f"flows/{name}.flow.json"):
        return {}
    return {str(name): store.stored_json(gathering.sources, f"flows/{name}.flow.json", "flow")}


class _Room:
    """Collects files to send until the size limit is reached."""

    def __init__(self, gathering: Gathering) -> None:
        """Start empty for one run."""
        self.gathering, self.left = gathering, DESIGN_CHARS
        self.sent: dict[str, str] = {}
        self.not_supplied: list[str] = []

    def take(self, relative: str) -> None:
        """Send one file, or name it as not supplied."""
        sources = self.gathering.sources
        if not guard.may_open_design(self.gathering.install_root, sources, relative):
            self.not_supplied.append(relative)
            return
        path = sources.workspace / relative
        # A font or a logo is no text; it is named to the author instead of ending the run.
        if path.stat().st_size > self.left or "\0" in (guard.file_text(path) or "\0"):
            self.not_supplied.append(relative)
            return
        self.sent[relative] = sources.read(relative, "design source")
        self.left -= len(self.sent[relative])


def _strings(value: Any) -> Iterator[str]:
    """Every string of a frontmatter value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _pointed(text: str) -> list[str]:
    """The paths the UI context's frontmatter points to."""
    parts = text.replace("\r\n", "\n").split("---\n")
    if len(parts) < 3 or parts[0].strip():
        return []
    try:
        return list(_strings(yaml.safe_load(parts[1])))
    except (yaml.YAMLError, ValueError, RecursionError):
        return []


def _rendering(name: str, data: dict[str, Any]) -> str:
    """The workspace path of a stored mockup's HTML."""
    return f"{store.TRUTH_ROOT}/mockups/{PurePosixPath(name).parent}/{data.get('renders')}"


def _renderings(
    stored: dict[str, dict[str, Any]], extends: object, request: str,
) -> list[str]:
    """The HTML of the screen being extended and of every screen the request names."""
    words = request.casefold()
    return [
        _rendering(name, data)
        for name, data in stored.items()
        if name == extends or str(data.get("screen", "")).casefold() in words
    ]


def design_evidence(
    gathering: Gathering, stored: dict[str, dict[str, Any]], upstream: dict[str, Any],
) -> dict[str, Any]:
    """The component's stored mockups, their renderings and the app's design system."""
    component = store.component_key(upstream["component"])
    own = {name: data for name, data in stored.items()
           if store.component_key(data.get("component")) == component}
    room = _Room(gathering)
    workspace: Path = gathering.sources.workspace
    room.take(UI_CONTEXT)
    pointed = _pointed(room.sent.get(UI_CONTEXT, ""))
    renderings = _renderings(own, upstream.get("extends"), gathering.inputs["request"])
    for relative in dict.fromkeys([*renderings, *pointed]):
        if (workspace / relative).is_file() and relative != UI_CONTEXT:
            room.take(relative)
    for name, data in own.items():
        guard.remember(gathering.install_root, gathering.sources, _rendering(name, data))
    return {"stored_mockups": own, "design_files": room.sent,
            "design_files_not_supplied": room.not_supplied}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:45 [python-coder]: A design source that is no text is listed as not
#   supplied; every stored rendering of the component is remembered. (#DK-700a-5-x)
# ====================================================================
