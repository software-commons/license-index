"""Compact deterministic exact-record checks for a reviewed profile cohort.

This catches mechanical defects without printing claims or replacing source review.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("packet", type=Path)
parser.add_argument("--cohort", type=int, required=True)
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
p = args.packet
source = args.source.read_bytes()
source_sha = hashlib.sha256(source).hexdigest()
manifest_bytes = (p / "frozen-record-manifest.json").read_bytes()
manifest = json.loads(manifest_bytes)
assert source_sha == manifest["source_sha256"]
assert {name: hashlib.sha256((p / name).read_bytes()).hexdigest()
        for name in manifest["records"]} == manifest["records"]
cohorts = json.loads((p / "cohorts.json").read_bytes())
assert cohorts["frozen_manifest_sha256"] == hashlib.sha256(manifest_bytes).hexdigest()
cohort = next(row for row in cohorts["cohorts"] if row["number"] == args.cohort)
selected = set(cohort["claim_ids"])
claims = {row["id"]: row for name in manifest["records"] if "/claim/" in name
          if (row := json.loads((p / name).read_bytes())) and row["id"] in selected}
edges = {row["claim"]["id"]: row for name in manifest["records"] if "/dependency/" in name
         if (row := json.loads((p / name).read_bytes())) and row["claim"]["id"] in selected}
assert set(claims) == set(edges) == selected
assert len(claims) == len(edges) == 2 * len(cohort["attributes"])
source_edges = mapping_edges = spans_checked = 0
for identity, claim in claims.items():
    edge = edges[identity]
    assert edge["claim"] == {"kind": "claim", "id": identity, "revision": 1}
    if edge["basis"]["kind"] == "source":
        source_edges += 1
        assert edge["citation"]["modality"] == claim["modality"]
        if all(key in edge["citation"] for key in ("start", "end", "sha256")):
            begin, end = edge["citation"]["start"], edge["citation"]["end"]
            assert begin < end <= len(source)
            assert hashlib.sha256(source[begin:end]).hexdigest() == edge["citation"]["sha256"]
        spans = re.findall(r"\[(\d+),(\d+)\) sha256:([0-9a-f]{64})", edge["citation"]["locator"])
        assert len(spans) >= 2
        for begin, end, sha in spans:
            assert hashlib.sha256(source[int(begin):int(end)]).hexdigest() == sha
            spans_checked += 1
    else:
        mapping_edges += 1
        assert claim["predicate"] == "attribute-mapping"
        value = json.loads(claim["value"])
        assert edge["basis"] == value["source_claim"]
        premise = claims[value["source_claim"]["id"]]
        assert claim["subject"] == premise["subject"]
        assert claim["scope"]["licensing-attribute"] == value["attribute_id"]
        assert value["attribute_id"] in cohort["attributes"]
        assert all(claim["scope"].get(key) == item for key, item in premise["scope"].items())
print(json.dumps({"packet": p.name, "cohort": args.cohort,
                  "claims": len(claims), "source_edges": source_edges,
                  "mapping_edges": mapping_edges, "source_spans_rehashed": spans_checked,
                  "source_sha256": source_sha, "mechanical_preflight": "pass"}))
