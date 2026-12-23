"""
MODULE: kernel.standalone_agent.output
GOAL: Check the actual proposed YAML files and their links before any write, then write the
    whole validated batch atomically — one file per proposed criterion, never a silent store
    write, nothing partial on failure.
BUSINESS CONTEXT: DK-700a-3 emits each proposed criterion as a separate reviewable file the
    consumer store must still accept, never applied silently. DK-700a-4 validates the actual
    files and their parent/child links against config/ac_store_schema.json before publication,
    and requires the result envelope and the files it names to agree on the produced set.
ARCHITECTURE: Validate the serialized batch in private staging. Exclusive creation
    protects existing files and failures roll back only this run's new entries.
"""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import jsonschema
import yaml

from kernel.standalone_agent.ba.records import Proposal
from kernel.standalone_agent.errors import fail_output_rejected
from kernel.standalone_agent.flow_resolution import FlowContext


def _source_map(records: dict[str, dict], flow: FlowContext, catalog: str) -> dict[str, str]:
    """Index the batch by node after checking each source and the selected node set."""
    by_node = {}
    for ac_id, data in records.items():
        links = data.get("product_truth")
        if not isinstance(links, list) or len(links) != 1:
            fail_output_rejected(f"Missing or ambiguous source link for {ac_id}")
        link = links[0]
        node = link.get("node")
        if (node not in flow.nodes or node in by_node or link.get("flow") != flow.flow_id
                or link.get("mock_data") != catalog or link.get("node_kind") != flow.nodes[node].kind):
            fail_output_rejected(f"Invalid source link for {ac_id}")
        by_node[node] = ac_id
    if by_node.keys() != flow.nodes.keys():
        fail_output_rejected("The proposed records do not cover the requested nodes")
    return by_node


def _check_links(records: dict[str, dict], parent: str, flow: FlowContext, catalog: str) -> None:
    """Check exact node coverage, source identity and both directions of each edge."""
    by_node = _source_map(records, flow, catalog)
    for node_id, node in flow.nodes.items():
        ac_id = by_node[node_id]
        record = records[ac_id]
        expected = parent if node.kind == "step" else by_node.get(node.from_node or "")
        children = {by_node[n] for n, child in flow.nodes.items() if child.from_node == node_id}
        level = "L2" if node.kind == "step" else "L3"
        if (record.get("level") != level or record.get("depends_on") != [expected]
                or ac_id.rpartition("-")[0] != expected or set(record.get("covered_by", [])) != children):
            fail_output_rejected(f"Invalid parent or child links for {ac_id}")


def _same_bytes(existing: Path, staged: Path) -> bool:
    """True when ``existing`` is a file already holding exactly the staged content."""
    return existing.is_file() and existing.read_bytes() == staged.read_bytes()


def write_manifest(output_dir: Path, name: str, text: str) -> None:
    """Publish one extra batch document with exclusive creation (identical content is kept)."""
    try:
        with TemporaryDirectory(dir=output_dir, prefix=".manifest-") as directory:
            staged = Path(directory) / name
            staged.write_text(text, encoding="utf-8")
            if not _same_bytes(output_dir / name, staged):
                os.link(staged, output_dir / name)
    except OSError as exc:
        fail_output_rejected(f"Manifest publication failed: {exc}")


def write_batch(
    output_dir: Path, proposals: list[Proposal], result_files: list[str], ac_schema: dict[str, Any],
    *, parent: str, flow: FlowContext, catalog: str, resume: bool = False,
) -> None:
    """Validate the actual staged YAML before publishing any named proposal.

    With ``resume`` a destination already holding the identical bytes is left as it is, so a
    replay never reapplies an interrupted write; any other existing file is still refused.
    """
    if sorted(result_files) != sorted(proposal.filename for proposal in proposals):
        fail_output_rejected("The result and the proposed files disagree")
    records = {}
    created = []
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_dir, prefix=".proposals-") as directory:
            stage = Path(directory)
            validator = jsonschema.validators.validator_for(ac_schema)(ac_schema)
            for proposal in proposals:
                name = proposal.filename
                if Path(name).name != name or not name.endswith(".yaml"):
                    fail_output_rejected(f"Unsafe proposal filename: {name}")
                path = stage / name
                path.write_text(yaml.safe_dump(proposal.data, sort_keys=False, allow_unicode=True),
                                encoding="utf-8")
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                validator.validate(data)
                ac_id = data["id"]
                if name != f"{ac_id}.yaml" or ac_id in records:
                    fail_output_rejected(f"Duplicate or mismatched AC identity: {name}")
                records[ac_id] = data
            _check_links(records, parent, flow, catalog)
            for name in result_files:
                destination = output_dir / name
                if resume and _same_bytes(destination, stage / name):
                    continue
                os.link(stage / name, destination)
                created.append(destination)
    except (OSError, UnicodeError, yaml.YAMLError, jsonschema.ValidationError) as exc:
        for path in created:
            path.unlink(missing_ok=True)
        fail_output_rejected(f"Proposal validation or publication failed: {exc}")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: Proposal now lives in
#   kernel.standalone_agent.ba.records (shared by the scripted and live
#   Claude providers) rather than kernel.standalone_agent.ba.scripted;
#   this module's own validation and publication logic is unchanged.
#   (#DK-700a-2-ii)
# - 2026-12-22 12:00 [python-coder]: write_batch(resume=True) keeps identical existing
#   files for replay; added write_manifest for the repair manifest. (#DK-700f-5)
# ====================================================================
