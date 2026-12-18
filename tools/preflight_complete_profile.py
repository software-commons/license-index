"""Fast, deterministic preflight for a full-profile SCES claim packet.

This is a consumer and integrity check before independent review. It does not
replace substantive source review or the pinned SCES validator.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("packet", type=Path)
parser.add_argument("--repo", type=Path, required=True)
parser.add_argument("--release", required=True)
parser.add_argument("--candidate-id", required=True)
args = parser.parse_args()
if not __debug__:
    parser.error("profile integrity checks require Python assertions enabled")
sys.path.insert(0, str(args.repo))
from tools.licensing_framework import KnowledgeSnapshot, load_attribute_bindings, load_definitions  # noqa: E402
from tools.preflight_claims import read_release  # noqa: E402

definitions_path = args.repo / "licensing/attributes/v1.json"
definitions = json.loads(definitions_path.read_bytes())
questions = {item["id"]: item for item in definitions["attributes"]}
release, selected, _ = read_release(args.repo, args.release)
entities = [json.loads(path.read_bytes()) for path in (args.repo / "registry/entities").rglob("*.json")]
candidate_entity = next(item for item in entities if item.get("id") == args.candidate_id)
revision = json.loads((args.repo / "licensing/clauses/v1.json").read_bytes())["knowledge_revision"]
existing = load_attribute_bindings((args.repo / "licensing/attribute-bindings/v1.json").read_bytes(),
                                   revision, selected_claims=selected)
vocabulary = load_definitions(definitions_path)
baseline = KnowledgeSnapshot._project_export(
    {"release": release, "claims": selected, "entities": entities},
    vocabulary, bindings=existing, bindings_reviewed=True, qualification="synthetic")
candidate = next(item for item in baseline.candidates if item.id == args.candidate_id)
missing = set(questions) - set(candidate.facts)

claims = [json.loads(path.read_bytes()) for path in (args.packet / "sces/records/claim").glob("*.json")]
edges = [json.loads(path.read_bytes()) for path in (args.packet / "sces/records/dependency").glob("*.json")]
by_id = {item["id"]: item for item in claims}
assert len(by_id) == len(claims), "duplicate claim IDs"
assert len({item["id"] for item in edges}) == len(edges), "duplicate edge IDs"
assert all(item["claim"]["id"] in by_id for item in edges), "orphan edge"
for edge in edges:
    claim = by_id[edge["claim"]["id"]]
    if edge["basis"]["kind"] == "source":
        assert edge["citation"]["modality"] == claim["modality"], (
            "source citation modality mismatch", edge["id"])
maps = [item for item in claims if item["predicate"] == "attribute-mapping"]
bindings = {item["scope"]["licensing-attribute"]: item for item in maps}
assert len(bindings) == len(maps), "duplicate attribute mapping"
assert set(bindings) == missing, {"missing_proposals": sorted(missing - set(bindings)),
                                  "overlapping_proposals": sorted(set(bindings) - missing)}
assert all(item["subject"] == "e-" + args.candidate_id for item in claims), "candidate subject mismatch"

semantic_flags = []
for attribute, item in bindings.items():
    value = json.loads(item["value"])
    assert value["attribute_id"] == attribute, "mapping value/scope mismatch"
    assert value["source_claim"]["id"] in by_id, "missing mapping premise"
    assert any(edge["claim"]["id"] == item["id"] and
               edge["basis"]["id"] == value["source_claim"]["id"] for edge in edges), "missing premise edge"
    if (value["state"] == "explicit_absence" and
            questions[attribute]["question"].startswith("Should recipients be allowed")):
        semantic_flags.append({"attribute": attribute,
                               "concern": "review bounded absence against the full permission question; do not infer permission from silence"})
    selected.append({"claim": by_id[value["source_claim"]["id"]],
                     "dependencies": [edge for edge in edges if edge["claim"]["id"] == value["source_claim"]["id"]]})
    selected.append({"claim": item,
                     "dependencies": [edge for edge in edges if edge["claim"]["id"] == item["id"]]})

projection = KnowledgeSnapshot._project_export(
    {"release": release, "claims": selected, "entities": entities},
    vocabulary, bindings=existing, bindings_reviewed=True,
    qualification="synthetic")
target = next(item for item in projection.candidates if item.id == args.candidate_id)
assert set(target.facts) == set(questions), "consumer projection remains incomplete"
assert all(len(values) == 1 for values in target.facts.values()), "ambiguous consumer facts"
print(json.dumps({"candidate": candidate_entity.get("name", candidate.name),
                  "baseline_cells": len(candidate.facts), "proposed_cells": len(target.facts),
                  "new_mappings": len(maps), "claims": len(claims), "edges": len(edges),
                  "states": dict(Counter(value.state for values in target.facts.values() for value in values)),
                  "semantic_review_flags": semantic_flags,
                  "qualification": "synthetic preflight only; source/review/SCES selection pending"}, indent=2))
