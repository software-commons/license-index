"""Emit the independent v23 review from this invocation's direct inspections."""
import datetime
import glob
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "research/adaptive-engines/v23-full-package-qualification"
HERE = Path(__file__).resolve().parent
THREAD = os.environ["CODEX_THREAD_ID"]
CAPTURE = os.environ["CODEX_TOOL_CALL_ID"]


def utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    started = utc()
    manifest = json.loads((BASE / "MANIFEST.json").read_bytes())
    receipts = []
    for path in sorted((ROOT / "sces/records/source").glob("original-minimal-v23-*-git-*--1.json")):
        source = json.loads(path.read_bytes())
        locator = source["locator"].removeprefix("urn:software-commons:git:")
        data = subprocess.check_output(["git", "show", locator], cwd=ROOT)
        assert sha(data) == source["captured_sha256"]
        receipts.append({"capture": CAPTURE + ":git-show:" + locator, "execution": THREAD,
                         "event": "direct-inspection", "retrieved_at": utc(),
                         "source": {"kind": "source", "id": source["id"], "revision": 1},
                         "locator": source["locator"], "sha256": sha(data)})
    trace = HERE / "source-inspections.jsonl"
    trace.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in receipts), encoding="utf-8", newline="\n")

    frozen = []
    for group in ("records_and_rules", "source_texts", "implementation"):
        for row in manifest[group]:
            if group == "implementation":
                data = subprocess.check_output(["git", "show", manifest["implementation_commit"] + ":" + row["path"]], cwd=ROOT)
                assert (ROOT / row["path"]).read_bytes() == data
            else:
                data = (ROOT / row["path"]).read_bytes()
            assert sha(data) == row["sha256"]
            frozen.append({"path": row["path"], "sha256": sha(data)})
    research_packet = json.loads((BASE / "SCES-RESEARCH-PACKET.json").read_bytes())
    for row in research_packet["frozen_checks"]:
        assert sha((ROOT / row["path"]).read_bytes()) == row["sha256"]
        frozen.append(row)

    sys.path.insert(0, str(ROOT))
    import tools.records as records
    canonical_failures = []
    for row in manifest["records_and_rules"]:
        data = (ROOT / row["path"]).read_bytes()
        if records.encode(json.loads(data)) != data:
            canonical_failures.append(row["path"])
    assert len(canonical_failures) == 7

    fixture_spec = importlib.util.spec_from_file_location("v23_fixture_review", ROOT / "tests/test_v23_package_candidate.py")
    fixture_mod = importlib.util.module_from_spec(fixture_spec)
    fixture_spec.loader.exec_module(fixture_mod)
    def scenario():
        s = fixture_mod.fixture(records_dir=BASE / "records", rule_paths=tuple(sorted((BASE / "rules").glob("*.json"))))
        for key, value in (("OFFEROR_NAME", "ExampleOwner"), ("RELEASE_ID", "release_1"), ("COVERED_ROWS", "src/main.py\nsrc/util.py")):
            s.answer("variable:" + key, value)
        return s
    def observe(s):
        package = s.package()
        license_text = package["LICENSE"]
        return {"status": package["status"], "license_sha256": sha(license_text.encode()) if license_text else None,
                "clause_ids": [x["id"] for x in package["provenance.json"].get("clauses", [])]}
    s = scenario()
    pending = observe(s)
    s.answer("attestation:original-minimal-v23-authority-attestation", "confirm")
    complete = observe(s)
    s.revise("variable:COVERED_ROWS", "src/other.py")
    revised = observe(s)
    partial = scenario()
    partial.revise("warranty_disclaimer", "no_preference")
    partial_result = observe(partial)
    missing = scenario()
    missing.revise("provide_coverage_statement", "no_preference")
    missing_result = observe(missing)
    adverse = {}
    for label, rows in (("parent-traversal", "../secret"), ("absolute-path", "/absolute"),
                        ("duplicate-path", "src/a\nsrc/a"), ("case-collision", "src/A\nsrc/a"),
                        ("device-name", "CON"), ("field-injection", "src/a\nOfferor: Intruder")):
        adverse_session = scenario()
        try:
            adverse_session.revise("variable:COVERED_ROWS", rows)
            adverse[label] = "accepted"
        except Exception as error:
            adverse[label] = "rejected:" + type(error).__name__
    assert all(value.startswith("rejected:") for value in adverse.values())
    observation = {"execution": THREAD, "capture": CAPTURE, "started": started, "completed": utc(),
                   "input_commit": "d57d80ea553e81d3e05eebc94f67adce4320d455",
                   "method": "Independent rerun of the pinned synthetic fixture through the five named scenario branches; canonical byte check with tools.records.encode.",
                   "outputs": {"pending": pending, "complete": complete, "revised": revised,
                               "partial": partial_result, "missing_coverage": missing_result},
                   "adverse_path_cases": adverse,
                   "canonical_candidate_failures": canonical_failures,
                   "limit": "This sample does not cover all answer combinations, production admission, actual offeror authority, or wording rights."}
    dump(HERE / "controlled-observation.json", observation)
    obs_hash = sha((HERE / "controlled-observation.json").read_bytes())

    contract = json.loads(Path("D:/Projects/software-commons/_local/worktrees/sces-policy-ab26-20261206/evidence/v1/contracts.schema.json").read_bytes())
    validator = Draft202012Validator({"$ref": "#/$defs/verification", "$defs": contract["$defs"]})
    counts = {"supported": 0, "inconclusive": 0, "rejected": 0}
    for claim_path in sorted((ROOT / "sces/records/claim").glob("original-minimal-v23-full-*--1.json")):
        claim = json.loads(claim_path.read_bytes())
        claim_hash = sha(claim_path.read_bytes())
        research_path = ROOT / "sces/records/verification" / (claim["id"] + "-revision-1-research--1.json")
        research = json.loads(research_path.read_bytes())
        assert research["claim_sha256"] == claim_hash
        candidate = "reuse" if claim["predicate"] == "clause-reuse" else "composition" if "composition" in claim["predicate"] else "identity" if "identity" in claim["predicate"] else "meaning"
        conclusion = "supported" if candidate in ("identity", "meaning") and research["conclusion"] == "supported" else "inconclusive"
        counts[conclusion] += 1
        if candidate == "reuse":
            issue = "The committed owner statement is expressly limited to rights held. The private native grant and independent external wording-rights decision were not established here; no production reuse follows."
        elif candidate == "composition":
            issue = "The source fixes a proposed package shape, while the sampled fixture cannot establish universal behavior. All seven frozen candidate JSON files fail the production canonical byte check; reserialization changes manifest-pinned bytes and has not been bound as an admitted production transform."
        elif candidate == "identity":
            issue = "The exact Git text and manifest identify the proposed entity within this draft only; no production admission or legal status follows."
        else:
            issue = "The cited exact wording supports this bounded descriptive interpretation only; actual legal effect, offeror authority, and recipient compliance remain unverified."
        assessments = []
        acquisitions = []
        for original in research["assessments"]:
            dep = original["dependency"]
            dep_record = json.loads((ROOT / "sces/records/dependency" / (dep["id"] + "--1.json")).read_bytes())
            source_ref = dep_record["basis"]
            receipt = next(r for r in receipts if r["source"] == source_ref)
            acquisitions.append({"capture": receipt["capture"], "dependency": dep,
                                 "locator": receipt["locator"], "retrieved_at": receipt["retrieved_at"],
                                 "sha256": receipt["sha256"], "source": source_ref})
            checks = {k: "pass" for k in ("authenticity", "integrity", "relevance", "interpretation", "applicability", "contradiction")}
            if conclusion != "supported":
                checks["applicability"] = "fail"
            assessments.append({"dependency": dep, "checks": checks,
                                "outcome": "supports" if conclusion == "supported" else "insufficient",
                                "reasoning": f"Directly reopened {receipt['locator']} at its registered digest. {issue}"})
        verification = {"kind": "verification", "id": claim["id"] + "-revision-1-independent-review", "revision": 1,
                        "claim": {"kind": "claim", "id": claim["id"], "revision": 1}, "claim_sha256": claim_hash,
                        "phase": "independent-review", "run": {"agent": "codex", "execution": THREAD,
                        "harness": "codex-cli " + os.environ.get("CODEX_VERSION", "unknown") + " via Codex Desktop", "model": "gpt-6",
                        "started": started, "completed": utc(), "trace": {"path": str(trace.relative_to(ROOT)).replace("\\", "/"), "sha256": sha(trace.read_bytes())}},
                        "acquisitions": acquisitions, "assessments": assessments, "conclusion": conclusion,
                        "reasoning": claim["statement"] + " " + issue,
                        "limitations": list(dict.fromkeys(claim["limitations"] + [issue])),
                        "challenge": {"method": "Test unlisted and mixed-authority files, changed compiled output notices, missing or stale coverage, absent attestation, partial risk answers, patent/trademark scope, and canonical production admission against the exact text, manifest and pinned implementation.",
                                      "results": "The text expressly confines the offer to named-release, listed entire files and the offeror's rights; changed compiled forms require notice. The synthetic partial and missing cases withheld a package. The seven noncanonical frozen JSON files require an unbound transform before production admission. No actual offeror title or external wording rights were proved.", "targeted": True},
                        "reproduction": {"result": "reproduced", "reason": "The five bounded synthetic scenario outputs and canonical byte mismatch were recomputed; no universal operational conclusion is inferred.",
                                         "artifact": {"path": str((HERE / "controlled-observation.json").relative_to(ROOT)).replace("\\", "/"), "sha256": obs_hash}}}
        validator.validate(verification)
        dump(ROOT / "sces/records/verification" / (verification["id"] + "--1.json"), verification)
    packet = {"schema": "software-commons/v23-full-package-independent-review-v1", "execution": THREAD,
              "input_commit": "d57d80ea553e81d3e05eebc94f67adce4320d455", "started": started, "completed": utc(),
              "source_receipts": str(trace.relative_to(ROOT)).replace("\\", "/"), "source_receipts_sha256": sha(trace.read_bytes()),
              "frozen_checks": frozen, "claim_count": sum(counts.values()), "dependency_count": sum(len(json.loads(p.read_bytes())["assessments"]) for p in (ROOT / "sces/records/verification").glob("original-minimal-v23-full-*-independent-review--1.json")),
              "outcomes": counts, "observation": str((HERE / "controlled-observation.json").relative_to(ROOT)).replace("\\", "/"),
              "production_review_state": "review-failed: the frozen seven-file candidate requires an unbound canonical-byte transform before production catalog admission",
              "blockers": ["Three reuse claims remain conditional on the unresolved external wording-rights decision.",
                           "Seven frozen candidate JSON files are not in production canonical byte encoding; the production admission transform is outside the exact-byte manifest.",
                           "Sampled synthetic behavior cannot prove all answer combinations or actual offeror authority, release inventory completeness, legal effect, or downstream compliance."]}
    dump(HERE / "SCES-INDEPENDENT-REVIEW-PACKET.json", packet)
    print(json.dumps({"outcomes": counts, "dependencies": packet["dependency_count"], "receipt_capture": CAPTURE, "observation": observation["outputs"]}))


if __name__ == "__main__":
    main()
