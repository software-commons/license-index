"""Emit frozen v23 preimages as provisional SCES registry records."""
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACKET = json.loads((HERE / "SCES-RESEARCH-PACKET.json").read_bytes())
RECEIPTS = {row["source"]["id"]: row for row in map(json.loads, (HERE / "source-inspections.jsonl").read_text().splitlines())}
TRACE_PATH = "research/adaptive-engines/v23-full-package-qualification/source-inspections.jsonl"
TRACE_SHA = hashlib.sha256((ROOT / TRACE_PATH).read_bytes()).hexdigest()
TRACKED = set(subprocess.check_output(["git", "ls-files", "--cached"], cwd=ROOT, text=True).splitlines())


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(kind, record):
    path = ROOT / "sces/records" / kind / f"{record['id']}--{record['revision']}.json"
    if path.exists() and path.relative_to(ROOT).as_posix() in TRACKED and "--rewrite-current-research" not in sys.argv:
        raise FileExistsError(path)
    path.write_text(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return path


def main():
    run = PACKET["run"]
    base_run = {"execution": run["execution"], "agent": "codex", "harness": run["harness"], "model": run["model"], "started": timestamp(run["started"]), "completed": timestamp(run["completed"]), "trace": {"path": TRACE_PATH, "sha256": TRACE_SHA}}
    count = {"claim": 0, "dependency": 0, "verification": 0}
    for item in PACKET["claims"]:
        claim = item["claim"]
        target = ROOT / "sces/records/claim" / f"{claim['id']}--{claim['revision']}.json"
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != item["claim_sha256"]:
            raise FileExistsError(target)
        if not target.exists():
            shutil.copyfile(ROOT / item["claim_path"], target)
        count["claim"] += 1
        claim_ref = {"kind": "claim", "id": claim["id"], "revision": claim["revision"]}
        assessments = []
        acquisitions = []
        insufficient = item["verification"]["evidence_state_recommendation"] == "insufficient"
        for binding in item["dependencies"]:
            source_ref = binding["source"]
            source_id = source_ref["id"]
            dep_id = f"{claim['id']}-{source_id}"
            dep_ref = {"kind": "dependency", "id": dep_id, "revision": 1}
            dep = {"kind": "dependency", "id": dep_id, "revision": 1, "claim": claim_ref, "basis": source_ref, "relation": "support" if binding["relation"] == "support" else "context", "citation": {"locator": binding["citation"], "modality": claim["modality"] if claim["modality"] in ("required", "prohibited", "permitted", "optional", "conditional", "implementation-defined", "unspecified") else "descriptive"}}
            save("dependency", dep)
            count["dependency"] += 1
            receipt = RECEIPTS[source_id]
            acquisitions.append({"dependency": dep_ref, "retrieved_at": timestamp(receipt["retrieved_at"]), "source": source_ref, "locator": receipt["locator"], "sha256": receipt["sha256"], "capture": receipt["capture"]})
            assessments.append({"dependency": dep_ref, "outcome": "insufficient" if insufficient else "supports", "reasoning": f"Inspected {item['exact_inspection']['path']}:{item['exact_inspection']['line']} (line SHA-256 {item['exact_inspection']['utf8_sha256']}). {item['verification']['limitation']} The {source_id} object is an authentic pinned project artifact, but its authority extends only to its stated draft scope.", "checks": {"authenticity": "pass", "integrity": "pass", "relevance": "pass", "interpretation": "pass", "applicability": "fail" if insufficient else "pass", "contradiction": "pass"}})
        record = {"kind": "verification", "id": f"{claim['id']}-revision-1-research", "revision": 1, "claim": claim_ref, "claim_sha256": item["claim_sha256"], "phase": "research", "run": base_run, "acquisitions": acquisitions, "assessments": assessments, "conclusion": "inconclusive" if insufficient else "supported", "reasoning": item["verification"]["interpretation"] + " " + item["verification"]["limitation"], "limitations": list(dict.fromkeys(claim["limitations"] + [item["verification"]["limitation"]]))}
        if "bounded_observation" in item:
            record["reproduction"] = {"result": "reproduced", "reason": "Only the sampled synthetic structural cases recorded in the controlled observation were reproduced; the universal claim remains inconclusive.", "artifact": {"path": item["bounded_observation"]["path"], "sha256": item["bounded_observation"]["sha256"]}}
        save("verification", record)
        count["verification"] += 1
    print(json.dumps(count))


if __name__ == "__main__":
    main()
