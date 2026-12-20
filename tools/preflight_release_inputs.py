"""Cheap release-input and Git-history checks before pinned SCES replay.

These checks catch missing artifacts and stale consumer manifests. They do not
replace the pinned policy validator or its historical qualification gate.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import re
from pathlib import Path

from tools.distribution import validate_licensing_inputs
from tools.preflight_claims import read_release
from tools.qualification import _bind_payload, _blob_hash, _canonical, _claim_key, _exact_file, _git, _git_blobs
from tools.records import Catalog, DataError, decode, encode, local_path, require


def inherited_encoding_issues(previous, selection):
    """Detect exact UTF-8 to Windows-1252 recoding of inherited report text."""
    issues = []
    for field in ("scope", "exclusions", "limitations"):
        if field not in previous or field not in selection:
            continue
        old, current = previous[field], selection[field]
        items = [old] if field == "scope" else old
        for index, original in enumerate(items):
            if original.isascii():
                continue
            try:
                damaged = original.encode("utf-8").decode("cp1252")
            except UnicodeDecodeError:
                continue
            if field == "scope":
                if current.startswith(damaged) and not current.startswith(original):
                    issues.append("inherited-encoding:scope")
            elif damaged in current and damaged not in old:
                issues.append(f"inherited-encoding:{field}[{index}]")
    return issues


def clause_reference_issues(library, entities, selection):
    """Report all direct reference gaps before building the proposed selection."""
    from tools.clause_library import ClauseError, _check_identity_scope

    require(isinstance(selection, list), "expected a list of selected claim references")
    selected = dict(_claim_key(ref) for ref in selection)
    require(len(selected) == len(selection), "duplicate selected claim ID")
    issues = set()

    def check_ref(label, ref):
        name, revision = _claim_key(ref)
        if selected.get(name) != revision:
            other = f" (selected revision {selected[name]})" if name in selected else ""
            issues.add(f"{label}: missing {name}@{revision}{other}")

    def check_entity(identifier, kind, expected):
        require(isinstance(identifier, str), "invalid clause catalog entity reference")
        entity = entities.get(identifier)
        if (not entity or entity.get("kind") != kind or entity.get("state") != "active"
                or (kind == "clause" and entity.get("clause_key") != expected["clause-id"])
                or (kind == "composition-profile" and entity.get("profile_key") != expected["profile-key"])):
            issues.add(f"{identifier}: missing or incompatible active entity")
            return
        check_ref(f"{identifier} identity", entity["identity_claim"])
        try:
            _check_identity_scope(entity, {}, expected, identifier)
        except ClauseError as error:
            issues.add(str(error))

    for clause in library["clauses"]:
        label = clause["id"]
        check_entity(clause["entity_id"], "clause", {"clause-id": label, "clause-version": clause["version"]})
        refs = clause["qualifications"]
        require(isinstance(refs, dict) and set(refs) == {"meaning", "reuse", "composition"}
                and isinstance(refs["meaning"], list) and refs["meaning"], f"{label}: invalid qualifications")
        for ref in refs["meaning"]:
            check_ref(f"{label} meaning", ref)
        for role in ("reuse", "composition"):
            check_ref(f"{label} {role}", refs[role])
    for rule in library["rules"]:
        check_entity(rule["profile_entity_id"], "composition-profile",
                     {"profile-key": rule["profile_key"], "profile-version": rule["profile_version"]})
        check_ref(f"rule {rule['id']}", rule["qualification"])
    for alternative in library["equivalences"]:
        check_entity(alternative["entity_id"], "license", {})
        check_ref(f"equivalence {alternative['spec_sha256']}", alternative["qualification"])
    return sorted(issues)


def inspect_catalog(root):
    from tools.clause_records import assemble_clause_catalog, read_clause_record_bytes

    root = root.resolve()
    publication = decode(_exact_file(root / "sces/publication.json"))
    library = assemble_clause_catalog(_exact_file(root / "licensing/clauses/v1.json"),
                                      read_clause_record_bytes(root))
    issues = clause_reference_issues(library, Catalog(root).entities, publication["claims"])
    return {"release": publication["release"], "scope": "direct catalog references only",
            "clauses": len(library["clauses"]), "rules": len(library["rules"]),
            "issues": issues, "authoritative": False}


def _adoption_issue(root, report):
    adoption = "sces/adoption.json"
    frozen = _git_blobs(root, report.get("source_commit"), adoption)
    adoption_bytes = _exact_file(root / adoption)
    if frozen.get(adoption) != _blob_hash(adoption_bytes, "sha1"):
        return "frozen-adoption-mismatch"
    manifest = decode(adoption_bytes)
    pin = report.get("policy_sha256")
    if (not isinstance(manifest, dict) or not isinstance(pin, str)
            or not re.fullmatch("[0-9a-f]{64}", pin) or manifest.get("policy_sha256") != pin):
        return "release-adoption-policy-mismatch"
    return None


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
    elif issue := _adoption_issue(root, report):
        issues.append(issue)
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
    prior = publication.get("previous_report")
    if prior:
        path = prior["path"]
        require(path.startswith("sces/releases/") and path.endswith("/qualification.json")
                and len(path.split("/")) == 4 and path.split("/")[2] not in {"", ".", ".."},
                "invalid prior qualification path")
        previous = _git(root, "cat-file", "blob", f"{head}:{path}")
        if sha256(previous).hexdigest() != prior["sha256"]:
            issues.append("previous-report-digest")
        else:
            issues.extend(inherited_encoding_issues(decode(previous), publication))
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
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--base")
    mode.add_argument("--catalog-only", action="store_true",
                      help="check direct clause references against a proposed selection before building")
    parser.add_argument("--head")
    args = parser.parse_args()
    if args.catalog_only and args.head is not None:
        parser.error("--head requires --base")
    try:
        result = (inspect_catalog(args.root) if args.catalog_only else
                  inspect(args.root, args.base, "HEAD" if args.head is None else args.head))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, sort_keys=True))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
