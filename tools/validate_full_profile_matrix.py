"""Cheap shape and source checks before exact-record assembly and review."""
import argparse
import hashlib
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("matrix", type=Path)
p.add_argument("--repo", type=Path, required=True)
p.add_argument("--source", type=Path, required=True)
args = p.parse_args()
matrix = json.loads(args.matrix.read_bytes())
catalog = json.loads((args.repo / "licensing/attributes/v1.json").read_bytes())
questions = {row["id"]: row for row in catalog["attributes"]}
cells = matrix["cells"]
assert len(questions) == len(cells) == 33
assert len({row["id"] for row in cells}) == 33
assert {row["id"] for row in cells} == set(questions)
source = args.source.read_bytes()
assert matrix["publisher"]["sha256_observed"] == hashlib.sha256(source).hexdigest()
assert matrix["publisher"]["bytes"] == len(source)
for row in cells:
    question = questions[row["id"]]
    assert row["question"] == question["question"]
    assert row["options"] == question["options"]
    assert row["proposed_value"] in row["options"] or row["proposed_value"] in {
        "unresolved", "explicit_absence", "require"}, row["id"]
    assert isinstance(row["complete_question_answered"], bool)
    assert all(isinstance(row[key], str) and row[key].strip()
               for key in ("sections", "observation", "scope_and_counterpoints")), row["id"]
print(json.dumps({"cells": len(cells), "source_bytes": len(source),
                  "source_sha256": hashlib.sha256(source).hexdigest(),
                  "states": {state: sum(row["proposed_value"] == state for row in cells)
                             for state in sorted({row["proposed_value"] for row in cells})}}))
