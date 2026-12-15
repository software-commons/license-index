"""One bounded controlled observation of the frozen v23 synthetic package."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
THREAD = "01a2793c-e1d1-7583-b6c3-ccffce680b21"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def session(fixture):
    rules = tuple(sorted((HERE / "rules").glob("*.json")))
    s = fixture(records_dir=HERE / "records", rule_paths=rules)
    for key, value in (("OFFEROR_NAME", "ExampleOwner"), ("RELEASE_ID", "release_1"), ("COVERED_ROWS", "src/main.py\nsrc/util.py")):
        s.answer(f"variable:{key}", value)
    return s


def observed(package):
    license_text = package["LICENSE"]
    return {
        "status": package["status"],
        "license_sha256": sha(license_text.encode("utf-8")) if license_text is not None else None,
        "license_bytes": len(license_text.encode("utf-8")) if license_text is not None else None,
        "clause_ids": [row["id"] for row in package["provenance.json"].get("clauses", [])],
        "risk_ids": [row["id"] for row in package["review.json"].get("risks", [])],
        "unsupported": package["review.json"].get("unsupported_provisions", []),
        "attestations": package["license.json"].get("attestations", []),
    }


def main():
    tool_call = os.environ.get("CODEX_TOOL_CALL_ID")
    if not tool_call or not tool_call.startswith("exec-"):
        raise RuntimeError("actual Codex tool call required")
    begun = utc()
    manifest = json.loads((HERE / "MANIFEST.json").read_bytes())
    implementation = []
    for row in manifest["implementation"]:
        data = subprocess.check_output(["git", "show", f"{manifest['implementation_commit']}:{row['path']}"], cwd=ROOT)
        current = (ROOT / row["path"]).read_bytes()
        if sha(data) != row["sha256"] or current != data:
            raise ValueError(f"pinned implementation differs: {row['path']}")
        implementation.append({"path": row["path"], "sha256": sha(data)})
    spec = importlib.util.spec_from_file_location("v23_fixture", ROOT / "tests/test_v23_package_candidate.py")
    sys.path.insert(0, str(ROOT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    s = session(module.fixture)
    pending = observed(s.package())
    s.answer("attestation:original-minimal-v23-authority-attestation", "confirm")
    complete_package = s.package()
    complete = observed(complete_package)
    text = complete_package["LICENSE"]
    if not (pending["status"] == "incomplete" and pending["license_sha256"] is None and
            complete["status"] == "synthetic-test-only" and complete["clause_ids"] ==
            ["original-minimal-v23-grant", "original-minimal-v23-risk", "original-minimal-v23-coverage"] and
            complete["risk_ids"] == ["original-minimal-v23-authority-review"] and
            "Coverage statement\nOfferor: ExampleOwner" in text):
        raise AssertionError("complete package observation did not match bounded expectation")
    s.revise("variable:COVERED_ROWS", "src/other.py")
    after_revision = observed(s.package())
    partial = session(module.fixture)
    partial.revise("warranty_disclaimer", "no_preference")
    partial_result = observed(partial.package())
    missing_coverage = session(module.fixture)
    missing_coverage.revise("provide_coverage_statement", "no_preference")
    coverage_result = observed(missing_coverage.package())
    record = {
        "schema": "software-commons/v23-bounded-controlled-observation-v1",
        "execution": THREAD,
        "capture": tool_call,
        "started": begun,
        "completed": utc(),
        "fixture": "tests/test_v23_package_candidate.py::fixture",
        "implementation_commit": manifest["implementation_commit"],
        "implementation": implementation,
        "candidate_records_and_rules": manifest["records_and_rules"],
        "inputs": {"synthetic": True, "answers": "fixture's 12 grant/risk decisions plus ExampleOwner, release_1, and src/main.py\\nsrc/util.py", "scenarios": ["complete before attestation", "complete after confirmation", "coverage rows revised", "warranty decision omitted", "coverage decision omitted"]},
        "outputs": {"pending": pending, "complete": complete, "after_revision": after_revision, "partial": partial_result, "missing_coverage": coverage_result},
        "scope_limit": "One synthetic exact-byte observation. It does not establish all answer combinations, caller authority, external wording rights, later recipient conduct, or production selection.",
    }
    (HERE / "controlled-observation.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"capture": tool_call, "complete_license_sha256": complete["license_sha256"], "statuses": {key: value["status"] for key, value in record["outputs"].items()}}))


if __name__ == "__main__":
    main()
