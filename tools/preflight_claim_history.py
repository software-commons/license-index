"""Compare retained claim arrays with frozen SCES records before a policy migration."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from .distribution import _read_git_blobs
from .preflight_claims import matches_adoption, preflight_claim_paths
from .qualification import (
    _blob_hash, _canonical, _git, _git_blobs, _read_claim_artifacts,
)
from .records import DataError, decode, require
from .review_evidence import _PHASES, _SUPPORT, _key, _record_path


def _check_rows(rows, records, *, edges=None):
    if edges is None:
        edges = defaultdict(list)
    for path, record in records.items():
        identity = _key(record, "claim", "dependency")
        require(path == _record_path(identity), f"record identity differs from path: {path}")
        if identity[0] == "dependency":
            edges[_key(record["claim"], "claim")].append(record)
    count = 0
    for row in rows:
        identity = _key(row["claim"], "claim")
        path = _record_path(identity)
        require(path in records and _canonical(records[path]) == _canonical(row["claim"]),
                f"historical claim differs from frozen record: {path}")
        expected = sorted(edges[identity], key=_key)
        require(_canonical(expected) == _canonical(row["dependencies"]),
                f"historical dependencies differ from frozen records: {path}")
        count += len(expected)
    return count


def _reviewed_claims(report, records, edges):
    selected = {_key(ref, "claim") for ref in report["claims"]}
    reviewed = set()
    pending = list(selected)
    count = 0
    while pending:
        identity = pending.pop()
        if identity in reviewed:
            continue
        require(_record_path(identity) in records, "missing historical supporting claim")
        reviewed.add(identity)
        for edge in edges[identity]:
            count += 1
            if edge["relation"] in _SUPPORT:
                basis = _key(edge["basis"], "source", "claim")
                if basis[0] == "claim":
                    pending.append(basis)
    expected = {"selected": len(selected), "dependencies": count,
                "registered": sum(record["kind"] == "claim" for record in records.values())}
    require(_canonical(report.get("coverage")) == _canonical(expected),
            "historical coverage differs from frozen records")
    return sorted(reviewed), count


def _verification_summary(raw):
    record = decode(raw)
    key = _key(record, "verification")
    summary = {"record": dict(zip(("kind", "id", "revision"), key, strict=True)),
               "phase": record["phase"], "execution": record["run"]["execution"],
               "result": record["conclusion"], "record_sha256": sha256(raw).hexdigest()}
    return key, _key(record["claim"], "claim"), record["claim_sha256"], summary


def _check_summaries(root, report, reviewed, objects, digests, cache):
    """Compare historical summaries to source bytes, without issuing a review verdict."""
    rows = report.get("verifications")
    require(isinstance(rows, list) and len(rows) == len(reviewed) * len(_PHASES),
            "incomplete historical review summaries")
    for start in range(0, len(rows), 512):
        batch = rows[start:start + 512]
        paths = [_record_path(_key(row["record"], "verification")) for row in batch]
        require(all(path in objects for path in paths), "missing frozen verification")
        missing = {path: objects[path] for path in paths if objects[path] not in cache}
        if missing:
            for path, raw in _read_git_blobs(root, missing, {}).items():
                oid = missing[path]
                require(_blob_hash(raw, "sha1") == oid, f"frozen blob mismatch: {path}")
                cache[oid] = _verification_summary(raw)
        for index, (path, row) in enumerate(zip(paths, batch, strict=True), start):
            position, phase = divmod(index, len(_PHASES))
            key, claim, digest, summary = cache[objects[path]]
            require(_record_path(key) == path and claim == reviewed[position]
                    and digest == digests[objects[_record_path(claim)]]
                    and summary["phase"] == _PHASES[phase] and summary == row,
                    f"historical verification differs from frozen record: {path}")


def inspect_history(root, commit):
    """Audit every release directory, including withdrawals. Never select or authorize one."""
    root = root.resolve()
    tree = _git_blobs(root, commit, "sces/releases")
    releases = defaultdict(set)
    for path in tree:
        parts = path.split("/")
        require(len(parts) == 4, f"unexpected release entry: {path}")
        releases[parts[2]].add(path)
    require(releases, "no historical releases")
    cache, digests, summaries = {}, {}, {}
    adoptions = {}
    checked = []
    for name, paths in sorted(releases.items()):
        report_path = f"sces/releases/{name}/qualification.json"
        require(report_path in paths, f"missing qualification: {name}")

        def read(path):
            data = _git(root, "cat-file", "blob", tree[path])
            require(_blob_hash(data, "sha1") == tree[path], f"historical blob mismatch: {path}")
            return data

        report = decode(read(report_path))
        require(report["release"] == name and isinstance(report["artifacts"], list),
                f"invalid historical report: {name}")
        files = preflight_claim_paths(name, report)
        require(paths == {report_path, *files}, f"unexpected historical files: {name}")
        source = report["source_commit"]
        try:
            objects = _git_blobs(root, source, "sces/adoption.json", "sces/records/claim", "sces/records/dependency",
                                 "sces/records/verification")
            _git(root, "merge-base", "--is-ancestor", source, commit)
        except DataError as error:
            raise DataError(f"{name}: cannot establish frozen source {source} in ancestry of {commit}") from error
        # A historical report follows its own source, even after a policy migration.
        adoption = objects.pop("sces/adoption.json", None)
        require(adoption is not None, f"{name}: missing historical adoption")
        if adoption not in adoptions:
            raw = _git(root, "cat-file", "blob", adoption)
            require(_blob_hash(raw, "sha1") == adoption, f"{name}: historical adoption blob mismatch")
            adoptions[adoption] = decode(raw)
        require(matches_adoption(report, adoptions[adoption]),
                f"{name}: historical policy differs from frozen adoption")
        rows = _read_claim_artifacts(report, files, read, limit_single=True)
        inputs = {path: oid for path, oid in objects.items() if not path.startswith("sces/records/verification/")}
        missing = {path: oid for path, oid in inputs.items() if oid not in cache}
        for path, raw in _read_git_blobs(root, missing, {}).items():
            oid = objects[path]
            require(_blob_hash(raw, "sha1") == oid, f"frozen blob mismatch: {path}")
            cache[oid] = decode(raw)
            if cache[oid]["kind"] == "claim":
                digests[oid] = sha256(raw).hexdigest()
        records = {path: cache[oid] for path, oid in inputs.items()}
        edges = defaultdict(list)
        count = _check_rows(rows, records, edges=edges)
        reviewed, total = _reviewed_claims(report, records, edges)
        _check_summaries(root, report, reviewed, objects, digests, summaries)
        checked.append({"release": name, "source": source, "claims": len(rows),
                        "dependencies": count, "parts": len(files), "reviewed_claims": len(reviewed),
                        "reviewed_dependencies": total, "verifications": len(report["verifications"])})
        del rows, report
    return {"commit": commit, "authoritative": False, "releases": checked}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="full local Git commit ID")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        result = inspect_history(args.root, args.commit)
    except (DataError, KeyError, TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, sort_keys=True))
