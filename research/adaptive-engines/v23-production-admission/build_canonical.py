"""Freeze canonical catalog bytes for the reviewed v23 research candidate.

This is a deterministic, unselected projection. It does not qualify reuse or
establish legal meaning, composition, or a production release.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.clause_records import assemble_clause_catalog
from tools.records import encode


HERE = Path(__file__).resolve().parent
SOURCE = ROOT / "research/adaptive-engines/v23-full-package-qualification"
INPUT_COMMIT = "07af823a4a56d7431e6a3a2636d69923e0bc131d"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def build() -> dict:
    source_manifest_path = SOURCE / "MANIFEST.json"
    source_manifest = json.loads(source_manifest_path.read_bytes())
    output: dict[str, bytes] = {}
    entries = []
    for section in ("records", "rules"):
        for source_path in sorted((SOURCE / section).glob("*.json")):
            source_raw = source_path.read_bytes()
            row = json.loads(source_raw)
            canonical = encode(row)
            destination = HERE / section / source_path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(canonical)
            assert json.loads(destination.read_bytes()) == row
            production_path = f"licensing/clauses/{section}/{source_path.name}"
            output[production_path] = canonical
            entries.append({
                "id": row["id"], "section": section,
                "research_path": source_path.relative_to(ROOT).as_posix(),
                "research_sha256": sha(source_raw),
                "canonical_path": destination.relative_to(ROOT).as_posix(),
                "canonical_sha256": sha(canonical),
                "production_path": production_path,
                "qualifications": row.get("qualifications", row.get("qualification")),
            })
    assembled = assemble_clause_catalog(
        (ROOT / "licensing/clauses/v1.json").read_bytes(), output)
    assert len(assembled["clauses"]) == 3
    assert len(assembled["rules"]) == 4
    manifest = {
        "schema": "software-commons/v23-production-admission-candidate-v1",
        "status": "unselected-canonical-projection",
        "input_commit": INPUT_COMMIT,
        "predecessor": {
            "path": source_manifest_path.relative_to(ROOT).as_posix(),
            "sha256": sha(source_manifest_path.read_bytes()),
        },
        "implementation_commit": source_manifest["implementation_commit"],
        "implementation": source_manifest["implementation"],
        "source_texts": source_manifest["source_texts"],
        "records_and_rules": entries,
        "method": "Parse each frozen research JSON object and serialize it with pinned tools.records.encode; retain identical parsed fields and qualification references, then assemble through tools.clause_records.",
        "limits": [
            "This projection is not a selected SCES release or production clause catalog.",
            "Canonical byte changes require a new exact production integrity and independent review binding.",
            "Three clause-reuse claims retain the unresolved external wording-rights prerequisite.",
        ],
    }
    (HERE / "MANIFEST.json").write_bytes(encode(manifest))
    return manifest


if __name__ == "__main__":
    result = build()
    print("canonical catalog inputs", len(result["records_and_rules"]))
