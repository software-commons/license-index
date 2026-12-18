"""Cheap release-input and Git-history checks before pinned SCES replay.

These checks catch missing artifacts and stale consumer manifests. They do not
replace the pinned policy validator or its historical qualification gate.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.distribution import validate_licensing_inputs
from tools.preflight_claims import read_release
from tools.qualification import _bind_payload, _blob_hash, _canonical, _exact_file, _git, _git_blobs
from tools.records import Catalog, DataError, decode, encode, local_path


def inspect(root: Path, base: str, head: str = "HEAD") -> dict:
    root = root.resolve()
    selection_path = "sces/publication.json"
    raw = _exact_file(root / selection_path)
    publication = decode(raw)
    release = publication["release"]
    report, claims, identities = read_release(root, release)
    identities[selection_path] = _blob_hash(raw, "sha1")
    issues = []
    if (report.get("source_commit") != publication.get("source_commit")
            or report.get("selection_sha256") != sha256(raw).hexdigest()):
        issues.append("release-report-pin")
    else:
        adoption = "sces/adoption.json"
        frozen = _git_blobs(root, report.get("source_commit"), adoption)
        if frozen.get(adoption) != _blob_hash(_exact_file(root / adoption), "sha1"):
            issues.append("frozen-adoption-mismatch")
    if _canonical(sorted(publication["claims"], key=lambda row: row["id"])) != _canonical(report["claims"]):
        issues.append("selected-claim-identities")
    catalog = Catalog(root)
    # A policy-valid claim can still fail the Index's exact field contract.
    try:
        _bind_payload(catalog.entities, claims)
    except DataError as error:
        issues.append("canonical-binding:" + str(error))
    # A newer release can reuse an older catalog. Bind its actual bytes and
    # validate the selected references against that catalog's own revision.
    try:
        validate_licensing_inputs(catalog, report, claims)
    except DataError as error:
        issues.append("frozen-licensing-inputs:" + str(error))
    current = _exact_file(root / "registry/coverage/current.json")
    snapshot = decode(current)
    archive = local_path(root, snapshot["snapshot"])
    if not archive.is_file() or archive.read_bytes() != current:
        issues.append("coverage-archive")
    if snapshot["assessment"]["qualification"].get("selected_claims") != len(claims):
        issues.append("coverage-selected-count")
    if encode(catalog.coverage(claims, schema_version=snapshot["schema_version"])) != encode(snapshot["assessment"]):
        issues.append("coverage-live-ledger")
    base = _git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    head = _git(root, "rev-parse", "--verify", "--end-of-options", head + "^{commit}").decode().strip()
    checked = []
    for commit in _git(root, "rev-list", "--reverse", f"{base}..{head}").decode().splitlines():
        # Compare Git object IDs after checking the live SHA-256 digests once.
        # This also detects a changed selection or report with unchanged row counts.
        blobs = _git_blobs(root, commit, selection_path, f"sces/releases/{release}")
        if selection_path not in blobs:
            continue
        if blobs[selection_path] != identities[selection_path]:
            historical = decode(_git(root, "cat-file", "blob", blobs[selection_path]))
            if historical.get("release") != release:
                continue
        checked.append(commit)
        if blobs != identities:
            issues.append("history-release-mismatch:" + commit)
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
