"""Focused SCES schema and frozen-byte integrity check for the research packet."""
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
POLICY = Path("D:/Projects/software-commons/_local/worktrees/sces-policy-ab26-20261206/evidence/v1/contracts.schema.json")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    contract = json.loads(POLICY.read_bytes())
    packet = json.loads((HERE / "SCES-RESEARCH-PACKET.json").read_bytes())
    receipts = [json.loads(line) for line in (HERE / "source-inspections.jsonl").read_text(encoding="utf-8").splitlines()]
    assert packet["source_receipts_sha256"] == digest(HERE / "source-inspections.jsonl")
    assert len(packet["claims"]) == 27 and len(receipts) == 6 and len(packet["frozen_checks"]) == 37
    claim_validator = Draft202012Validator({"$ref": "#/$defs/claim", "$defs": contract["$defs"]})
    source_validator = Draft202012Validator({"$ref": "#/$defs/source", "$defs": contract["$defs"]})
    dependency_validator = Draft202012Validator({"$ref": "#/$defs/dependency", "$defs": contract["$defs"]})
    verification_validator = Draft202012Validator({"$ref": "#/$defs/verification", "$defs": contract["$defs"]})
    for item in packet["claims"]:
        claim_validator.validate(item["claim"])
        assert digest(ROOT / item["claim_path"]) == item["claim_sha256"]
        assert digest(ROOT / "sces/records/claim" / f"{item['claim']['id']}--1.json") == item["claim_sha256"]
        verification_path = ROOT / "sces/records/verification" / f"{item['claim']['id']}-revision-1-research--1.json"
        verification = json.loads(verification_path.read_bytes())
        verification_validator.validate(verification)
        assert verification["claim_sha256"] == item["claim_sha256"]
        excerpt = item["exact_inspection"]
        line = (ROOT / excerpt["path"]).read_text(encoding="utf-8").splitlines()[excerpt["line"] - 1]
        assert line == excerpt["text"]
        assert hashlib.sha256(line.encode()).hexdigest() == excerpt["utf8_sha256"]
        assert item["dependencies"]
        for dep in item["dependencies"]:
            dep_id = f"{item['claim']['id']}-{dep['source']['id']}"
            dependency_validator.validate(json.loads((ROOT / "sces/records/dependency" / f"{dep_id}--1.json").read_bytes()))
            source_path = ROOT / "sces/records/source" / f"{dep['source']['id']}--{dep['source']['revision']}.json"
            source = json.loads(source_path.read_bytes())
            source_validator.validate(source)
            assert source["captured_sha256"] == dep["source_sha256"]
    for item in packet["frozen_checks"]:
        assert digest(ROOT / item["path"]) == item["sha256"]
    for item in receipts:
        assert item["execution"] == packet["run"]["execution"] and item["event"] == "direct-inspection"
        source_path = ROOT / "sces/records/source" / f"{item['source']['id']}--1.json"
        source = json.loads(source_path.read_bytes())
        assert item["sha256"] == source["captured_sha256"] == digest(ROOT / source["artifact"]["path"])
    reuse = [x for x in packet["claims"] if x["claim"]["predicate"] == "clause-reuse"]
    assert len(reuse) == 3 and all(x["verification"]["evidence_state_recommendation"] == "insufficient" for x in reuse)
    print(f"SCES frozen research preflight: 27 claim and verification schemas, {sum(len(item['dependencies']) for item in packet['claims'])} dependency schemas, 6 source schemas/receipts, 37 frozen hashes, and 3 conditional reuse exclusions passed")


if __name__ == "__main__":
    main()
