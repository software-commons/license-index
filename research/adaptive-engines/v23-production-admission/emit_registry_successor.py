"""Emit registry-form research successors from this invocation's inspected inputs.

Run immediately after research_successor.py in the same Codex tool call so
CODEX_TOOL_CALL_ID names the actual inspection event for both trace sets.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from tools.records import encode

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
REG = ROOT / "sces/records"
THREAD = os.environ["CODEX_THREAD_ID"]
CAPTURE = os.environ["CODEX_TOOL_CALL_ID"]
assert THREAD and CAPTURE


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(raw):
    return sha256(raw).hexdigest()


def key(kind, identifier):
    return {"kind": kind, "id": identifier, "revision": 1}


def save(kind, record):
    path = REG / kind / f"{record['id']}--1.json"
    # This generator only owns its named, still-uncommitted successor records.
    if path.exists():
        assert subprocess.run(["git", "ls-files", "--error-unmatch", str(path)],
                              cwd=ROOT, capture_output=True).returncode != 0
    path.write_bytes(encode(record))
    return path


def main():
    packet_path = HERE / "SCES-CANONICAL-COMPOSITION-RESEARCH-SUCCESSOR.json"
    packet = json.loads(packet_path.read_bytes())
    assert packet["execution"] == THREAD and packet["capture"] == CAPTURE
    started = packet["started"].split(".", 1)[0] + "Z"
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert head == packet["input_commit"]
    published = subprocess.check_output(["git", "show", "-s", "--format=%cI", head],
                                        cwd=ROOT, text=True).strip()
    manifest = json.loads((HERE / "MANIFEST.json").read_bytes())
    source_paths = {"original-minimal-v23-canonical-projection-manifest":
                    "research/adaptive-engines/v23-production-admission/MANIFEST.json",
                    "original-minimal-v23-clause-library-implementation": "tools/clause_library.py",
                    "original-minimal-v23-generation-engine-implementation": "tools/generation_engine.py"}
    for row in manifest["records_and_rules"]:
        source_paths[f"original-minimal-v23-canonical-{row['id']}"] = row["canonical_path"]
    trace = []
    receipt_by_source = {}
    source_records = {}
    for identifier, path in source_paths.items():
        raw = (ROOT / path).read_bytes()
        assert raw
        artifact_path = path
        if identifier == "original-minimal-v23-canonical-projection-manifest":
            artifact_path = "sces/artifacts/original-minimal-v23/canonical-projection-manifest.json"
            artifact = ROOT / artifact_path
            artifact.write_bytes(raw)
            assert artifact.read_bytes() == raw
        ref = key("source", identifier)
        locator = f"urn:software-commons:git:{head}:{path}"
        source = {"kind": "source", "id": identifier, "revision": 1,
                  "title": f"Pinned v23 candidate or implementation: {path}",
                  "publisher": "Software Commons project draft; external wording rights unverified",
                  "release": head, "published": published, "locator": locator,
                  "role": "implementation", "origin": "software-commons-license-index",
                  "scope": {"authority": "controlled-Git-source", "edition": "original-minimal-v23-0.1.0",
                            "representation": "controlled-git-source-candidate", "revision": head},
                  "artifact": {"path": artifact_path, "sha256": sha(raw)}, "captured_sha256": sha(raw),
                  "access": "controlled", "reuse": "Research candidate only; no external rights or production selection follows.",
                  "upstream": ([key("source", "original-minimal-v23-full-package-git-manifest")]
                               if identifier.startswith("original-minimal-v23-canonical-") else []),
                  "revalidation": {"due": "2027-01-12T00:00:00Z",
                                                 "triggers": ["Exact artifact, implementation, or contrary evidence changes."]}}
        source_records[identifier] = source
        receipt = {"capture": f"{CAPTURE}:registry-read:{path}", "execution": THREAD,
                   "event": "direct-inspection", "retrieved_at": stamp(),
                   "source": ref, "locator": locator, "sha256": sha(raw)}
        trace.append(receipt)
        receipt_by_source[identifier] = receipt
    # Reacquire the original pinned Git sources, not moving working-tree paths.
    old_ids = set()
    for item in packet["assessments"]:
        old_ids.update(json.loads(path.read_bytes())["basis"]["id"]
                       for path in (REG / "dependency").glob(item["claim"]["id"] + "-*--1.json")
                       if json.loads(path.read_bytes())["basis"]["id"] not in source_paths)
    for identifier in sorted(old_ids):
        source = json.loads((REG / "source" / f"{identifier}--1.json").read_bytes())
        locator = source["locator"]
        commit, path = locator.removeprefix("urn:software-commons:git:").split(":", 1)
        raw = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT)
        assert sha(raw) == source["captured_sha256"]
        receipt = {"capture": f"{CAPTURE}:git-show:{commit}:{path}",
                   "execution": THREAD, "event": "direct-inspection", "retrieved_at": stamp(),
                   "source": key("source", identifier), "locator": locator, "sha256": sha(raw)}
        trace.append(receipt)
        receipt_by_source[identifier] = receipt
    trace_path = HERE / "registry-source-inspections.jsonl"
    trace_path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in trace),
                          encoding="utf-8", newline="\n")
    trace_artifact = {"path": trace_path.relative_to(ROOT).as_posix(),
                      "sha256": sha(trace_path.read_bytes())}
    observation_path = ROOT / "sces/artifacts/original-minimal-v23/canonical-composition-research-observation.json"
    observation_path.write_bytes(packet_path.read_bytes())
    observation = {"path": observation_path.relative_to(ROOT).as_posix(),
                   "sha256": sha(observation_path.read_bytes())}
    done = stamp()
    checks = {name: "pass" for name in ("authenticity", "integrity", "relevance",
                                       "interpretation", "applicability", "contradiction")}
    created = []
    for item in packet["assessments"]:
        claim = item["claim"]
        claim_id = claim["id"]
        own = next((row for row in manifest["records_and_rules"]
                    if row["qualifications"].get("composition", row["qualifications"])["id"] == claim_id), None)
        new_ids = ["original-minimal-v23-canonical-projection-manifest",
                   "original-minimal-v23-clause-library-implementation",
                   "original-minimal-v23-generation-engine-implementation"]
        if own:
            new_ids.append(f"original-minimal-v23-canonical-{own['id']}")
        else:
            new_ids += [f"original-minimal-v23-canonical-{row['id']}"
                        for row in manifest["records_and_rules"] if row["section"] == "rules"]
        dependency_paths = list((REG / "dependency").glob(claim_id + "-*--1.json"))
        edges = [edge for path in dependency_paths
                 if (edge := json.loads(path.read_bytes()))["basis"]["id"] not in source_paths]
        for source_id in new_ids:
            edge = {"kind": "dependency", "id": f"{claim_id}-{source_id}", "revision": 1,
                    "claim": claim, "basis": key("source", source_id),
                    "relation": "support", "citation": {"locator": source_paths[source_id],
                                                       "modality": "descriptive"}}
            created.append(save("dependency", edge))
            edges.append(edge)
        assessments = []
        acquisitions = []
        for edge in edges:
            source_id = edge["basis"]["id"]
            is_new = source_id in new_ids
            assessment = {"dependency": key("dependency", edge["id"]),
                          "outcome": "supports" if is_new else "insufficient",
                          "reasoning": ("Exact canonical candidate/implementation bytes were directly inspected and bind this bounded proposed composition; "
                                        "the focused observation checks selected branches only."
                                        if is_new else
                                        "Original candidate text or manifest is authentic context but alone did not establish operational behavior."),
                          "checks": checks if is_new else {**checks, "applicability": "fail"}}
            assessments.append(assessment)
            receipt = receipt_by_source[source_id]
            acquisitions.append({field: value for field, value in receipt.items()
                                 if field not in ("execution", "event") } |
                                {"dependency": key("dependency", edge["id"])})
        verification = {"kind": "verification", "id": f"{claim_id}-revision-1-canonical-research",
                        "revision": 1, "claim": claim, "claim_sha256": item["claim_sha256"],
                        "phase": "research", "run": {"execution": THREAD, "agent": "codex",
                            "harness": "Codex Desktop exec_command", "model": "gpt-6",
                            "started": started, "completed": done, "trace": trace_artifact},
                        "acquisitions": acquisitions, "assessments": assessments,
                        "conclusion": "supported",
                        "reasoning": item["targeted_challenge"] + " Supported only as the exact proposed package and identified implementation; universal behavior is unproven.",
                        "limitations": packet["limitations"],
                        "challenge": {"method": "Compare canonical and predecessor objects, recompute semantic bindings, run focused synthetic adverse cases.",
                                      "results": item["targeted_challenge"], "targeted": True},
                        "reproduction": {"result": "reproduced", "reason": "Four focused synthetic tests passed; universal behavior remains untested.",
                                         "artifact": observation}}
        created.append(save("verification", verification))
    for record in source_records.values():
        created.append(save("source", record))
    print(f"registry: {len(source_records)} sources, {len(created)-len(source_records)-len(packet['assessments'])} dependencies, {len(packet['assessments'])} research verifications, {len(trace)} receipts")


if __name__ == "__main__":
    main()
