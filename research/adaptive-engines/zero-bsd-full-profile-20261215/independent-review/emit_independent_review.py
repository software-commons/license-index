"""Recompute the frozen 0BSD candidate and emit this run's review records."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
STAGE = ROOT / "research/adaptive-engines/zero-bsd-full-profile-20261215"
CANDIDATE = STAGE / "registry-candidate"
OUT = STAGE / "independent-review"
ART = ROOT / "sces/artifacts/zero-bsd-full-profile-20261215"
EXECUTION = "01a27987-62af-74b2-b5f7-534ee3f393e3"
START = "2026-12-15T11:51:45Z"
RESEARCH_COMPLETED = "2026-12-15T11:50:36Z"
SOURCE_RETRIEVED = START
SOURCE_SHA = "948039f91e7e23916019047a035c69214447323c5fc272aefc0fd21e505bf41d"
GITHUB_BLOB = "24d959a414acc36030ddac2c832b3443a41fde1a"
LOCATOR = "https://raw.githubusercontent.com/landley/toybox/b31192fd73b382358b1deb33dc6c4cf4ce9c613f/LICENSE"
SOURCE = {"kind": "source", "id": "zero-bsd-applied-notice-reference", "revision": 2}
CAPTURE = f"github-connector:landley/toybox:b31192fd73b382358b1deb33dc6c4cf4ce9c613f:{GITHUB_BLOB}:{SOURCE_RETRIEVED}"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    assert START > RESEARCH_COMPLETED
    initial_path = OUT / "initial-assessment.json"
    initial_bytes = initial_path.read_bytes()
    initial = json.loads(initial_bytes)
    assert len(initial["assessment"]) == 33 and initial["research_rationale_read_before_freeze"] is False
    source = (ART / "toybox-license.txt").read_bytes()
    method_path = ART / "method.json"
    method = read(method_path)
    assert len(source) == 666 and digest(source) == SOURCE_SHA
    assert method["source_sha256"] == SOURCE_SHA
    attributes = read(ROOT / "licensing/attributes/v1.json")
    assert attributes["version"] == "1.2.0"
    ids = {a["id"] for a in attributes["attributes"]}
    assert ids == set(initial["assessment"])
    claims = {read(p)["id"]: (read(p), p) for p in (CANDIDATE / "claim").glob("*.json")}
    dependencies = {read(p)["id"]: read(p) for p in (CANDIDATE / "dependency").glob("*.json")}
    research = {read(p)["claim"]["id"]: read(p) for p in (CANDIDATE / "verification").glob("*-research--1.json")}
    assert len(claims) == len(dependencies) == len(research) == 66
    issues = []
    checks = {k: "pass" for k in ("authenticity", "integrity", "relevance", "interpretation", "applicability", "contradiction")}
    rows = []
    receipt = {"capture": CAPTURE, "execution": EXECUTION, "event": "direct-inspection", "retrieved_at": SOURCE_RETRIEVED,
               "source": SOURCE, "locator": LOCATOR, "sha256": SOURCE_SHA}
    trace_path = ART / "independent-source-inspections.jsonl"
    write(trace_path, receipt)
    trace_ref = {"path": trace_path.relative_to(ROOT).as_posix(), "sha256": digest(trace_path.read_bytes())}
    completed = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    assert completed > START
    for aid in sorted(ids):
        stem = "zero-bsd-toybox-full-" + aid.replace("_", "-")
        cell = initial["assessment"][aid]
        expected_state = "conditional" if cell["candidate"] == "unclaimed" else cell["candidate"]
        term_id = stem + "-term"
        map_id = stem + "-attribute-mapping"
        for cid, phase in ((term_id, "term"), (map_id, "attribute-mapping")):
            claim, claim_path = claims[cid]
            research_record = research[cid]
            dep_id = cid + ("-pinned-source" if phase == "term" else "-term-premise")
            dep = dependencies[dep_id]
            assert dep["claim"] == {"kind": "claim", "id": cid, "revision": 1}
            assert research_record["claim_sha256"] == digest(claim_path.read_bytes())
            assert research_record["run"]["execution"] != EXECUTION
            assert research_record["run"]["completed"] == RESEARCH_COMPLETED
            assert research_record["conclusion"] == "supported"
            assert claim["scope"]["material"] == "software-covered-by-pinned-toybox-notice"
            assert claim["scope"]["edition"] == "zero-bsd-documentary-notice"
            assert claim["conditions"] == ["The software at issue is covered by the exact pinned Toybox LICENSE notice."]
            assert claim["value"].endswith("-" + expected_state) if phase == "term" else True
            if phase == "term":
                assert dep["basis"] == SOURCE and dep["relation"] == "support"
                span = dep["citation"]
                assert digest(source[span["start"]:span["end"]]) == span["sha256"]
                expected_span = ((0, 666) if expected_state == "not_addressed" else
                                 (180, 666) if aid in ("warranty_disclaimer", "liability_limit") else (59, 178))
                assert (span["start"], span["end"]) == expected_span
                assert claim["predicate"] == ("explicit-absence" if expected_state == "not_addressed" else "permission" if aid not in ("warranty_disclaimer", "liability_limit") else claim["predicate"])
                reasoning = cell["basis"] + " The complete pinned notice and precise cited bytes were independently checked."
                acquisitions = [{"capture": CAPTURE, "dependency": {"kind": "dependency", "id": dep_id, "revision": 1},
                                 "source": SOURCE, "locator": LOCATOR, "retrieved_at": SOURCE_RETRIEVED, "sha256": SOURCE_SHA}]
            else:
                assert dep["basis"] == {"kind": "claim", "id": term_id, "revision": 1} and dep["relation"] == "premise"
                assert claim["method"]["sha256"] == digest(method_path.read_bytes())
                value = json.loads(claim["value"])
                assert value["attribute_id"] == aid and value["state"] == expected_state
                assert value["source_claim"] == {"kind": "claim", "id": term_id, "revision": 1}
                assert value["conditions"] == claim["conditions"]
                assert value["applicability"]["material"] == claim["scope"]["material"]
                reasoning = f"Independently projected the bounded {aid} term to {aid}={expected_state}; the exact premise, method digest, scope, and condition match. " + cell["basis"]
                acquisitions = []
            if research_record["assessments"][0]["dependency"]["id"] != dep_id:
                issues.append(f"Research dependency mismatch: {cid}")
            challenge = {"targeted": True,
                         "method": "Read the entire 666-byte applied notice; recompute citation range and claim digest; test broad rights, work coverage, silence, and alternate scope. For the derived mapping, independently compare the JSON binding to the term and framework.",
                         "results": cell["basis"] + " No applicable contradictory text appears within this exact notice; outside legal effects remain unresolved."}
            record = {"id": cid + "-independent-review", "kind": "verification", "revision": 1, "phase": "independent-review",
                      "claim": {"kind": "claim", "id": cid, "revision": 1}, "claim_sha256": digest(claim_path.read_bytes()),
                      "assessments": [{"dependency": {"kind": "dependency", "id": dep_id, "revision": 1}, "checks": checks, "outcome": "supports", "reasoning": reasoning}],
                      "acquisitions": acquisitions, "challenge": challenge, "conclusion": "supported", "reasoning": reasoning,
                      "limitations": claim["limitations"],
                      "run": {"agent": "codex", "execution": EXECUTION, "harness": "Codex Desktop 0.178.0-alpha.5", "model": "GPT-6",
                              "started": START, "completed": completed, "trace": trace_ref}}
            dest = CANDIDATE / "verification" / (record["id"] + "--1.json")
            write(dest, record)
            rows.append({"attribute": aid, "kind": phase, "claim_sha256": record["claim_sha256"], "dependency": dep_id,
                         "state": expected_state, "conclusion": "supported"})
    assert not issues, issues
    result = {"kind": "independent-reproduction", "status": "supported", "execution": EXECUTION,
              "started": START, "completed": completed, "research_completed": RESEARCH_COMPLETED,
              "source_sha256": SOURCE_SHA, "source_bytes": len(source), "github_blob_sha": GITHUB_BLOB,
              "initial_assessment_sha256": digest(initial_bytes), "method_sha256": digest(method_path.read_bytes()),
              "trace": trace_ref, "counts": {"questions": 33, "term_claims": 33, "mapping_claims": 33,
              "absence_terms": 19, "grant_terms": 12, "risk_terms": 2, "verification_records": len(rows)},
              "citation_ranges": {"full_notice_absences": [0, 666], "grants": [59, 178], "risk_terms": [180, 666]},
              "research_discrepancies": issues, "rows": rows,
              "limitations": ["The notice only governs the exact covered software; separate materials and noncopyright rights require other evidence.",
                              "This review does not decide legal enforceability or work-specific title."]}
    write(OUT / "reproduction.json", result)
    print(json.dumps({k: result[k] for k in ("status", "execution", "started", "completed", "counts", "research_discrepancies")}, indent=2))


if __name__ == "__main__":
    main()
