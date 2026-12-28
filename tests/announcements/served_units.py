"""The regulation's units for tests: the served index where it exists, else the sentences the repository itself quotes.

The index (data/rag_v2_index) is not in git. In a clean checkout the rules, the playbooks and the workflow around them are still
tested; that a quote is word for word in the regulation is what only a checkout with the index can say."""
from __future__ import annotations

import json
import re
import tomllib
from collections import defaultdict
from pathlib import Path

from campus247.infrastructure.knowledge.rag_v2_units import RagV2Units

ROOT = Path(__file__).resolve().parents[2]
# The index the server is started with (infra/cloud/render_units.py), else the one kept for tests.
NAMED = re.search(r'^INDEX = "([^"]+)"', (ROOT / "infra/cloud/render_units.py").read_text(encoding="utf-8"), re.M)
SERVED = next((p for p in (ROOT / NAMED[1] if NAMED else ROOT, ROOT / "data" / "rag_v2_index") if (p / "units.jsonl").is_file()), ROOT / "data" / "rag_v2_index")
HAS_INDEX = (SERVED / "units.jsonl").is_file()


def _quotes(node):
    if isinstance(node, dict):
        if "unit_id" in node and "quote" in node:
            yield node["unit_id"], node["quote"], node.get("version_id", "version"), node.get("path", "")
        for unit in node.get("sources", []):
            if isinstance(unit, str):  # a playbook names a clause without quoting it
                yield unit, "", "version", ""
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from _quotes(item)


def served_units(folder: Path) -> RagV2Units:
    if HAS_INDEX:
        return RagV2Units(SERVED)
    found, about = defaultdict(list), {}
    files = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "config/policy/rules").glob("*.json"))]
    files += [tomllib.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "config/procedures").glob("*.toml"))]
    for unit, quote, version, path in _quotes(files):
        found[unit].append(quote or f"Điều khoản {unit}")
        about[unit] = {"version_id": version, "path": re.split(r"\s*>\s*", path)}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "units.jsonl").write_text("".join(json.dumps({"unit_id": unit, "text": "\n".join(dict.fromkeys(quotes)), "document_id": "regulation",
        "doc_title": "Quy chế đào tạo", "doc_family": "regulation", **about[unit]}, ensure_ascii=False) + "\n" for unit, quotes in found.items()), encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps({"release_id": "quoted-sentences", "binding_sha256": "0" * 64}), encoding="utf-8")
    return RagV2Units(folder)
