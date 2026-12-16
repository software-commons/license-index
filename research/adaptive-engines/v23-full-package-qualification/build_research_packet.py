"""Capture an exact, provisional SCES research packet for the frozen v23 preimages."""
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
EXECUTION = "01a2793c-e1d1-7583-b6c3-ccffce680b21"
STARTED = "2026-12-15T10:26:03.067Z"  # session_meta ordinal 0 in this thread's local rollout
SOURCE_IDS = {
    "grant": "original-minimal-v23-grant-git-text",
    "risk": "original-minimal-v23-risk-git-text",
    "coverage": "original-minimal-v23-coverage-git-text",
    "body": "original-minimal-v23-body-git-text",
    "owner": "original-minimal-v23-owner-grant-git-record",
    "manifest": "original-minimal-v23-full-package-git-manifest",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def source_for(claim):
    suffix = claim["id"].removeprefix("original-minimal-v23-full-")
    if suffix.startswith("grant-"):
        names = ["grant", "body"]
    elif suffix.startswith("risk-"):
        names = ["risk", "body"]
    elif suffix.startswith("coverage-"):
        names = ["coverage"]
    else:
        names = ["manifest"]
    if suffix.endswith("-reuse"):
        names += ["owner"]
    names += ["manifest"]  # exact frozen record/rule identity, separate from text authority
    return list(dict.fromkeys(names))


def passage(claim):
    suffix = claim["id"].removeprefix("original-minimal-v23-full-")
    if suffix.endswith("-reuse"):
        return "OWNER-GRANT.md, exact-hash answer and rights-held limitation; external clearance unresolved"
    if suffix.startswith("grant-"):
        if any(x in suffix for x in ("coverage-statement", "license-text")):
            return "01-grant.txt, paragraph 3, distribution and coverage duties"
        if "composition" in suffix:
            return "01-grant.txt, paragraphs 1 and 3; frozen grant record requires coverage"
        if "identity" in suffix:
            return "01-grant.txt, full bytes; frozen grant record id, version and text_sha256"
        return "01-grant.txt, paragraphs 1-2 and 4, bounded copyright grant and exclusions"
    if suffix.startswith("risk-"):
        return "02-risk.txt, sole paragraph; frozen risk record for identity/composition"
    if suffix.startswith("coverage-"):
        return "03-coverage-template.txt, all six lines; frozen coverage record for identity/composition"
    if suffix.startswith("original-minimal-v23-"):
        return f"MANIFEST.json records_and_rules; rules/{suffix.removesuffix('-composition')}.json"
    return "MANIFEST.json claim_refs and records_and_rules; frozen profile and rule records"


def conclusion(claim):
    predicate = claim["predicate"]
    if predicate == "clause-reuse":
        return "conditional; external wording-rights decision unresolved"
    if predicate in ("clause-composition", "rule-composition", "composition-profile-identity"):
        return "insufficient for operational or production eligibility; static candidate only"
    return "supported within exact proposed-text scope; no independent review"


def exact_excerpt(claim):
    suffix = claim["id"].removeprefix("original-minimal-v23-full-")
    if suffix.endswith("-reuse"):
        path = ROOT / "sces/artifacts/original-minimal-v23/owner-grant-source.md"
        return str(path.relative_to(ROOT)).replace("\\", "/"), 3, path.read_text(encoding="utf-8").splitlines()[2]
    if suffix.startswith("grant-"):
        path = ROOT / "sces/artifacts/original-minimal-v23/01-grant.txt"
        line = 3 if "provide-" in suffix else 4 if "copyright-grant" in suffix else 1 if "identity" in suffix or "composition" in suffix else 2
    elif suffix.startswith("risk-"):
        path = ROOT / "sces/artifacts/original-minimal-v23/02-risk.txt"
        line = 1
    elif suffix.startswith("coverage-"):
        path = ROOT / "sces/artifacts/original-minimal-v23/03-coverage-template.txt"
        line = 1 if "identity" in suffix or "composition" in suffix else 2
    else:
        rule_id = suffix.removesuffix("-composition")
        path = HERE / "rules" / f"{rule_id}.json"
        if not path.exists():
            path = HERE / "MANIFEST.json"
        line = 1
    return str(path.relative_to(ROOT)).replace("\\", "/"), line, path.read_text(encoding="utf-8").splitlines()[line - 1]


def main():
    started = STARTED
    tool_call = os.environ.get("CODEX_TOOL_CALL_ID")
    if not tool_call or not tool_call.startswith("exec-"):
        raise RuntimeError("Real Codex tool call ID required for source captures")
    candidate = read_json(HERE / "CLAIM-PREIMAGES.json")
    manifest = read_json(HERE / "MANIFEST.json")
    receipts = []
    source_records = {}
    for name, source_id in SOURCE_IDS.items():
        source = read_json(ROOT / "sces/records/source" / f"{source_id}--1.json")
        source_records[name] = source
        locator = source["locator"]
        _, _, git_part = locator.partition("urn:software-commons:git:")
        commit, path = git_part.split(":", 1)
        event_at = now()
        result = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, capture_output=True, check=True)
        data = result.stdout
        artifact = (ROOT / source["artifact"]["path"]).read_bytes()
        if sha(data) != source["captured_sha256"] or data != artifact:
            raise ValueError(f"source identity mismatch: {source_id}")
        receipts.append({
            "capture": f"{tool_call}:git-show:{commit}:{path}",
            "execution": EXECUTION,
            "event": "direct-inspection",
            "retrieved_at": event_at,
            "source": {"kind": "source", "id": source_id, "revision": 1},
            "locator": locator,
            "sha256": sha(data),
            "bytes": len(data),
            "method": "git show exact pinned object; compared byte-for-byte with registered artifact",
        })
    frozen_checks = []
    for entry in candidate["claims"] + manifest["records_and_rules"] + manifest["source_texts"]:
        path = ROOT / entry["path"]
        actual = sha(path.read_bytes())
        if actual != entry["sha256"]:
            raise ValueError(f"frozen candidate mismatch: {path}")
        frozen_checks.append({"path": entry["path"], "sha256": actual})
    observation_path = HERE / "controlled-observation.json"
    observation = read_json(observation_path)
    if observation["execution"] != EXECUTION:
        raise ValueError("observation execution differs from research execution")
    claims = []
    for entry in candidate["claims"]:
        claim = read_json(ROOT / entry["path"])
        excerpt_path, excerpt_line, excerpt = exact_excerpt(claim)
        names = source_for(claim)
        dependencies = []
        for name in names:
            source = source_records[name]
            dependencies.append({
                "source": {"kind": "source", "id": source["id"], "revision": 1},
                "relation": "support" if name != "manifest" else "candidate-identity",
                "citation": passage(claim) if name != "manifest" else "MANIFEST.json, exact claim and component hashes",
                "source_sha256": source["captured_sha256"],
            })
        assessment = {
            "claim": claim,
            "claim_path": entry["path"],
            "claim_sha256": entry["sha256"],
            "exact_inspection": {"path": excerpt_path, "line": excerpt_line, "text": excerpt, "utf8_sha256": sha(excerpt.encode("utf-8"))},
            "dependencies": dependencies,
            "verification": {
                "phase": "research",
                "conclusion": conclusion(claim),
                "evidence_state_recommendation": "insufficient" if claim["predicate"] in ("clause-reuse", "clause-composition", "rule-composition", "composition-profile-identity") else "supported",
                "verification_state_recommendation": "unverified" if claim["predicate"] in ("clause-reuse", "clause-composition", "rule-composition", "composition-profile-identity") else "source-verified",
                "authenticity": "Exact pinned Git object reacquired; the owner-grant object is only a committed summary whose cited private native chat custody was not reacquired here." if claim["predicate"] == "clause-reuse" else "Exact pinned Git object reacquired; project draft, not independent external authority.",
                "integrity": "Pinned object, registered artifact and frozen candidate digests matched.",
                "relevance": "Exact candidate text or manifest applies to the preimage's stated revision.",
                "interpretation": f"The inspected passage at {excerpt_path}:{excerpt_line} is read only for the bounded proposition: {claim['statement']}",
                "applicability": "Only the claim's stated one-offeror, entire-file, rights-held, proposed package scope.",
                "contradiction": "No contrary material in the inspected controlled packet; external rights and actual offeror authority remain unverified.",
                "limitation": conclusion(claim),
            },
        }
        if claim["predicate"] in ("clause-composition", "rule-composition", "composition-profile-identity"):
            assessment["bounded_observation"] = {"path": str(observation_path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha(observation_path.read_bytes()), "capture": observation["capture"], "result": "Sampled synthetic package behavior only; the universal claim remains insufficient."}
        claims.append(assessment)
    packet = {
        "schema": "software-commons/v23-full-package-sces-research-packet-v1",
        "status": "provisional-research-only",
        "run": {"execution": EXECUTION, "agent": "Codex", "harness": "codex-cli 0.178.0-alpha.5 via Codex Desktop", "model": "gpt-6-sol", "started": started, "completed": now(), "provenance": "CODEX_THREAD_ID and cli_version in local rollout session_meta ordinal 0; model in this thread's token_usage_record; source capture tool call ID from CODEX_TOOL_CALL_ID in the executing command environment."},
        "policy": {"revision": "SCES-1.0", "commit": "ab26f278422772f2d9e5d4dd016407d14372a710", "sha256": "14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce"},
        "input_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "discovery_cutoff": now(),
        "method": "Direct inspection of six registered pinned Git source objects and all 27 frozen preimages, three records, four rules and source-text hashes. This is a bounded research execution, not an independent review or runtime observation.",
        "frozen_checks": frozen_checks,
        "source_receipts_path": str((HERE / "source-inspections.jsonl").relative_to(ROOT)).replace("\\", "/"),
        "controlled_observation": {"path": str(observation_path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha(observation_path.read_bytes()), "capture": observation["capture"], "started": observation["started"], "completed": observation["completed"], "finding": "One exact pinned-code synthetic case rendered the ordered grant, risk and coverage, reported the authority risk, withheld output before attestation, and withheld output after coverage-row revision or sampled omitted decisions. The universal operational preimage assertions remain insufficient for untested answer combinations."},
        "claims": claims,
        "unresolved": [
            "Three clause-reuse claims have unresolved external wording-rights clearance and are not production eligible.",
            "The committed owner-grant summary points to private native-chat custody. That original event was not reacquired in this run and the summary does not prove authorship or legal title; the owner's later AI-assisted originality declaration is not independent clearance.",
            "Static rule and composition artifacts do not prove runtime behavior for all answer combinations; their operational assertions remain insufficient pending focused implementation observation and independent review.",
            "Actual offeror copyright authority, third-party contributions, complete release inventory, and downstream compliance are unverified.",
            "No independent Codex review or release selection occurred in this execution.",
        ],
    }
    receipt_path = HERE / "source-inspections.jsonl"
    receipt_path.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in receipts), encoding="utf-8", newline="\n")
    packet["source_receipts_sha256"] = sha(receipt_path.read_bytes())
    (HERE / "SCES-RESEARCH-PACKET.json").write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"execution": EXECUTION, "claims": len(claims), "receipts": len(receipts), "frozen_checks": len(frozen_checks), "packet_sha256": sha((HERE / "SCES-RESEARCH-PACKET.json").read_bytes())}))


if __name__ == "__main__":
    main()
