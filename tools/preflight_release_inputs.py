"""Cheap release-input and Git-history checks before pinned SCES replay.

These checks catch missing artifacts and stale consumer manifests. They do not
replace the pinned policy validator or its historical qualification gate.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from tools.records import Catalog, decode, encode


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL)


def inspect(root: Path, base: str, head: str = "HEAD") -> dict:
    root = root.resolve()
    publication = decode((root / "sces/publication.json").read_bytes())
    release = publication["release"]
    report_path = f"sces/releases/{release}/qualification.json"
    report = decode((root / report_path).read_bytes())
    claim_path = f"sces/releases/{release}/claims.json"
    claims_raw = (root / claim_path).read_bytes()
    claims = decode(claims_raw)
    issues = []
    if report.get("release") != release or report.get("source_commit") != publication.get("source_commit"):
        issues.append("release-report-pin")
    if len(claims) != len(publication["claims"]):
        issues.append("selected-claim-count")
    for artifact in report.get("artifacts", []):
        path = root / artifact["path"]
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != artifact["sha256"]:
            issues.append("release-artifact-digest:" + artifact["path"])
    bindings = decode((root / "licensing/attribute-bindings/v1.json").read_bytes())
    if bindings.get("knowledge_revision") != release:
        issues.append("binding-release-pin")
    clause_catalog = decode((root / "licensing/clauses/v1.json").read_bytes())
    if clause_catalog.get("knowledge_revision") != release:
        issues.append("clause-catalog-release-pin")
    current = (root / "registry/coverage/current.json").read_bytes()
    snapshot = decode(current)
    archive = root / snapshot["snapshot"]
    if not archive.is_file() or archive.read_bytes() != current:
        issues.append("coverage-archive")
    if snapshot["assessment"]["qualification"].get("selected_claims") != len(claims):
        issues.append("coverage-selected-count")
    if encode(Catalog(root).coverage([item["claim"] for item in claims],
                                     schema_version=snapshot["schema_version"])) != encode(snapshot["assessment"]):
        issues.append("coverage-live-ledger")
    checked = []
    for commit in _git(root, "rev-list", "--reverse", f"{base}..{head}").decode().splitlines():
        try:
            historical = json.loads(_git(root, "show", f"{commit}:sces/publication.json"))
        except (subprocess.CalledProcessError, ValueError):
            continue
        if historical.get("release") != release:
            continue
        checked.append(commit)
        try:
            old_report = json.loads(_git(root, "show", f"{commit}:{report_path}"))
            for artifact in old_report["artifacts"]:
                data = _git(root, "show", f"{commit}:{artifact['path']}")
                if sha256(data).hexdigest() != artifact["sha256"]:
                    issues.append("history-artifact-digest:" + commit)
        except (subprocess.CalledProcessError, KeyError, ValueError):
            issues.append("history-artifact-missing:" + commit)
    if not checked:
        issues.append("history-release-not-in-range")
    return {"release": release, "selected": len(claims), "history_commits": len(checked),
            "issues": sorted(set(issues)), "authoritative": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    result = inspect(args.root, args.base, args.head)
    print(json.dumps(result, sort_keys=True))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
