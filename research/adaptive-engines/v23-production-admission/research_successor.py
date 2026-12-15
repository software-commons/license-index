"""Reproduce the bounded canonical v23 composition research packet.

Run from the repository root inside a Codex tool call. Receipts bind to the
actual CODEX_THREAD_ID and CODEX_TOOL_CALL_ID of that invocation.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from tools.clause_records import assemble_clause_catalog
from tools.records import encode


ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PRE = ROOT / "research/adaptive-engines/v23-full-package-qualification"
MANIFEST = HERE / "MANIFEST.json"
EXECUTION = os.environ["CODEX_THREAD_ID"]
CAPTURE = os.environ["CODEX_TOOL_CALL_ID"]
assert EXECUTION and CAPTURE


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def digest(raw):
    return sha256(raw).hexdigest()


def read(path):
    raw = (ROOT / path).read_bytes()
    return raw, json.loads(raw) if path.endswith(".json") else None


def semantic_clause(row):
    fields = ("id", "version", "text", "text_sha256", "expresses", "requires",
              "excludes", "order", "variables", "applicability", "source",
              "reuse_scope", "entity_id")
    value = {key: row[key] for key in fields}
    value["expresses"] = [[item["attribute"], item["decision"]] for item in row["expresses"]]
    if row.get("supporting"):
        value["supporting"] = True
    if row.get("variable_contracts"):
        value["variable_contracts"] = row["variable_contracts"]
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode())


def semantic_rule(row):
    fields = ("id", "version", "kind", "when", "message", "question_ids",
              "profile_key", "profile_version", "profile_entity_id")
    value = {key: row[key] for key in fields}
    value["when"] = [[item["attribute"], item["decision"]] for item in row["when"]]
    if row["kind"] == "package_profile":
        value["member_clause_ids"] = row["member_clause_ids"]
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode())


def main():
    started = now()
    input_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                           text=True).strip()
    manifest_raw, manifest = read(MANIFEST.relative_to(ROOT).as_posix())
    assert digest((ROOT / manifest["predecessor"]["path"]).read_bytes()) == manifest["predecessor"]["sha256"]
    inspected = [MANIFEST.relative_to(ROOT).as_posix(), manifest["predecessor"]["path"],
                 "licensing/clauses/v1.json", "tools/clause_records.py",
                 "tools/clause_library.py", "tools/generation_engine.py",
                 "tests/test_v23_package_candidate.py"]
    inspected += [r["canonical_path"] for r in manifest["records_and_rules"]]
    inspected += [r["research_path"] for r in manifest["records_and_rules"]]
    inspected += [r["path"] for r in manifest["source_texts"]]
    claim_ids = [
        "coverage-composition", "grant-composition", "risk-composition",
        "original-minimal-v23-authority-attestation-composition",
        "original-minimal-v23-authority-review-composition",
        "original-minimal-v23-coverage-required-composition",
        "original-minimal-v23-whole-package-composition", "profile-identity",
    ]
    inspected += [f"{PRE.relative_to(ROOT).as_posix()}/claim-preimages/original-minimal-v23-full-{name}--1.json"
                  for name in claim_ids]
    receipts = []
    sources = []
    for path in dict.fromkeys(inspected):
        raw, parsed = read(path)
        ref = {"kind": "source", "id": f"v23-canonical-inspection-{len(sources)+1}", "revision": 1}
        stamp = now()
        sources.append({"ref": ref, "path": path, "sha256": digest(raw),
                        "bytes": len(raw), "type": "local-pinned-Git-artifact",
                        "authority": "Exact proposed candidate or implementation at input commit; no external legal authority",
                        "accessed": stamp, "preservation": "retained in Git checkout",
                        "reuse_restriction": "research packet only; no conclusion about external wording rights"})
        receipts.append({"capture": f"{CAPTURE}:read:{path}", "execution": EXECUTION,
                         "event": "direct-inspection", "retrieved_at": stamp,
                         "source": ref, "locator": f"git:{input_commit}:{path}",
                         "sha256": digest(raw), "bytes": len(raw),
                         "method": "read exact retained bytes; parse JSON where applicable"})
        if parsed is not None:
            assert isinstance(parsed, (dict, list))
    by_path = {s["path"]: s for s in sources}
    production = {}
    cross_checks = []
    for row in manifest["records_and_rules"]:
        source_raw, source = read(row["research_path"])
        raw, canonical = read(row["canonical_path"])
        assert digest(source_raw) == row["research_sha256"]
        assert digest(raw) == row["canonical_sha256"] and encode(canonical) == raw
        assert source == canonical
        production[row["production_path"]] = raw
        ref = row["qualifications"]["composition"] if row["section"] == "records" else row["qualifications"]
        claim_path = f"{PRE.relative_to(ROOT).as_posix()}/claim-preimages/{ref['id']}--{ref['revision']}.json"
        claim_raw, claim = read(claim_path)
        value = json.loads(claim["value"])
        expected = semantic_clause(canonical) if row["section"] == "records" else semantic_rule(canonical)
        key = "record_sha256" if row["section"] == "records" else "rule_sha256"
        assert value[key] == claim["scope"]["spec-revision"] == expected
        cross_checks.append({"claim": {"id": claim["id"], "revision": 1},
                             "claim_path": claim_path, "claim_sha256": digest(claim_raw),
                             "canonical_path": row["canonical_path"],
                             "canonical_sha256": digest(raw),
                             "predecessor_path": row["research_path"],
                             "semantic_fingerprint": expected,
                             "parsed_object_equal": True, "canonical_encoding": True})
    catalog = assemble_clause_catalog((ROOT / "licensing/clauses/v1.json").read_bytes(), production)
    assert (len(catalog["clauses"]), len(catalog["rules"])) == (3, 4)
    test = subprocess.run(["python", "-m", "unittest",
                           "tests.test_v23_package_candidate.V23PackageCandidateTests.test_canonical_projection_admits_exact_unchanged_records",
                           "tests.test_v23_package_candidate.V23PackageCandidateTests.test_authority_assertion_is_revocable_and_not_inferred_from_names",
                           "tests.test_v23_package_candidate.V23PackageCandidateTests.test_every_partial_v23_unit_set_is_withheld",
                           "tests.test_v23_package_candidate.V23PackageCandidateTests.test_root_path_list_rejects_injection_and_ambiguity",
                           "-v"], cwd=ROOT, capture_output=True, text=True)
    assert test.returncode == 0, test.stderr
    receipts_path = HERE / "research-source-inspections.jsonl"
    receipts_path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in receipts), encoding="utf-8", newline="\n")
    # The claims remain exactly the original eight revisions. Assess only their
    # observed, proposed-package meaning; no production or rights disposition.
    notes = {
        "coverage-composition": "Template follows risk in the assembled order; the session validates offeror/release tokens and portable root-path rows. This does not validate actual ownership or inventory completeness.",
        "grant-composition": "Grant has order 1 and requires the coverage unit. In the tested profile, grant alone yields no LICENSE; independent completeness is a package-level inference, not a legal conclusion.",
        "risk-composition": "Risk has order 2 and its exact text contains no file inventory or affirmative permission. This is a textual observation only.",
        "original-minimal-v23-authority-attestation-composition": "The conditional rule requires a caller confirmation before package output; answer or inventory revision clears it. Confirmation is self-report and cannot prove actual authority.",
        "original-minimal-v23-authority-review-composition": "The conditional risk message expressly says title, third-party contributions, and inventory were not verified. No independent rights check is performed.",
        "original-minimal-v23-coverage-required-composition": "When copyright_grant is permit, require_answer targets provide_coverage_statement. It requires an explicit decision; the separate variable contract requires populated rows.",
        "original-minimal-v23-whole-package-composition": "package_profile lists three exact members; observed partial sets withhold LICENSE and complete synthetic set preserves order. The tests do not exhaust all possible answers or other catalogs.",
        "profile-identity": "All four exact rules share profile key/version and active profile entity ID; active is proposed registry state, not selected publication or legal effect.",
    }
    assessments = []
    for name in claim_ids:
        claim_path = f"{PRE.relative_to(ROOT).as_posix()}/claim-preimages/original-minimal-v23-full-{name}--1.json"
        raw, claim = read(claim_path)
        own = next((x for x in cross_checks if x["claim"]["id"] == claim["id"]), None)
        relevant = [claim_path, MANIFEST.relative_to(ROOT).as_posix(),
                    "tools/clause_library.py", "tools/generation_engine.py",
                    "tests/test_v23_package_candidate.py"]
        if own:
            relevant += [own["canonical_path"], own["predecessor_path"]]
            if name in ("coverage-composition", "grant-composition", "risk-composition"):
                source = json.loads(claim["value"])["source"]["path"]
                relevant.append(source)
        else:
            relevant += [r["canonical_path"] for r in manifest["records_and_rules"] if r["section"] == "rules"]
        dependencies = [{"source": by_path[path]["ref"], "path": path,
                         "sha256": by_path[path]["sha256"],
                         "assessment": "directly inspected and applicable to the exact proposed package; implementation and test evidence is bounded to identified code and cases"}
                        for path in dict.fromkeys(relevant)]
        assessments.append({"claim": {"kind": "claim", "id": claim["id"], "revision": 1},
                            "claim_sha256": digest(raw), "statement": claim["statement"],
                            "scope": claim["scope"], "dependencies": dependencies,
                            "verification": {"authenticity": "Pinned local Git artifacts and predecessor object were directly inspected; candidate authority only.",
                                             "integrity": "Predecessor and canonical hashes, parsed-object equality, canonical encoding, semantic fingerprint, and focused tests passed.",
                                             "relevance": "Exact claim revision and matching canonical component were checked.",
                                             "interpretation": notes[name],
                                             "applicability": "Bounded one-offeror, entire-file, complete-authority proposed v23 package and pinned implementation only.",
                                             "contradiction": "No contrary result in inspected bounded cases; universal runtime behavior and actual rights are untested.",
                                             "conclusion": "supported as a bounded proposed-package composition or identity description; provisional pending independent review"},
                            "targeted_challenge": notes[name]})
    packet = {"schema": "software-commons/v23-canonical-composition-research-successor-v1",
              "status": "provisional-research-only", "execution": EXECUTION,
              "capture": CAPTURE, "started": started, "completed": now(),
              "harness": "Codex Desktop exec_command", "model": "GPT-6 (session model)",
              "input_commit": input_commit,
              "projection_predecessor_commit": manifest["input_commit"],
              "policy": {"revision": "SCES-1.0", "commit": "ab26f278422772f2d9e5d4dd016407d14372a710",
                         "sha256": "14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce"},
              "discovery_cutoff": now(), "scope": "Eight unchanged v23 composition/rule/profile claim revisions only; exact canonical projection and pinned local implementation.",
              "excluded": ["Three unresolved clause-reuse claims", "Production selection, release qualification, external wording rights and legal effect"],
              "authority_hypothesis": "Primary project candidate artifacts and implementation support bounded descriptive composition claims; they do not establish external rights.",
              "source_inspections": receipts_path.relative_to(ROOT).as_posix(),
              "source_inspections_sha256": digest(receipts_path.read_bytes()),
              "sources": sources, "canonical_cross_checks": cross_checks,
              "observation": {"method": "Pinned assembler plus four focused synthetic unittest cases, including canonical equivalence, attestation revision, partial units, and invalid coverage rows.",
                              "assembler_clauses": 3, "assembler_rules": 4,
                              "test_command": "python -m unittest tests.test_v23_package_candidate.V23PackageCandidateTests.test_canonical_projection_admits_exact_unchanged_records tests.test_v23_package_candidate.V23PackageCandidateTests.test_authority_assertion_is_revocable_and_not_inferred_from_names tests.test_v23_package_candidate.V23PackageCandidateTests.test_every_partial_v23_unit_set_is_withheld tests.test_v23_package_candidate.V23PackageCandidateTests.test_root_path_list_rejects_injection_and_ambiguity -v",
                              "test_output": test.stderr, "exit_code": test.returncode},
              "assessments": assessments,
              "limitations": ["Synthetic test outputs are not production LICENSE outputs or a proof for all answer combinations.",
                              "The three wording-rights clause-reuse claims remain unresolved and outside this correction.",
                              "Caller confirmation is not evidence of actual copyright title, contribution inventory, or downstream compliance.",
                              "No independent review, disposition, release selection, or publication is made here."],
              "revalidation_triggers": ["Any change to canonical or source bytes, semantic fingerprints, implementation, profile selection, or contradictory test result.",
                                        "New evidence about external wording rights or offeror authority."]}
    (HERE / "SCES-CANONICAL-COMPOSITION-RESEARCH-SUCCESSOR.json").write_bytes(encode(packet))
    print(f"8 claims; {len(receipts)} direct-inspection receipts; {len(cross_checks)} semantic bindings; 4 focused tests passed")


if __name__ == "__main__":
    main()
