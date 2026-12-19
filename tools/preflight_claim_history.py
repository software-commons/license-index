"""Compare retained claim arrays with frozen SCES records before a policy migration."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from .distribution import _read_git_blobs
from .qualification import (
    PROPOSED_PARTS_POLICY, _blob_hash, _canonical, _claim_paths, _git, _git_blobs, _read_claim_artifacts,
)
from .records import DataError, decode, require
from .review_evidence import _key, _record_path


def _check_rows(rows, records):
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
    cache = {}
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
        files = _claim_paths(name, len(report["artifacts"]))
        require(paths == {report_path, *files}, f"unexpected historical files: {name}")
        require(len(files) == 1 or report["policy_sha256"] == PROPOSED_PARTS_POLICY,
                f"unexpected numbered claims: {name}")
        rows = _read_claim_artifacts(report, files, read, limit_single=True)
        source = report["source_commit"]
        try:
            objects = _git_blobs(root, source, "sces/records/claim", "sces/records/dependency")
            _git(root, "merge-base", "--is-ancestor", source, commit)
        except DataError as error:
            raise DataError(f"{name}: cannot establish frozen source {source} in ancestry of {commit}") from error
        missing = {path: oid for path, oid in objects.items() if oid not in cache}
        for path, raw in _read_git_blobs(root, missing, {}).items():
            oid = objects[path]
            require(_blob_hash(raw, "sha1") == oid, f"frozen blob mismatch: {path}")
            cache[oid] = decode(raw)
        count = _check_rows(rows, {path: cache[oid] for path, oid in objects.items()})
        checked.append({"release": name, "source": source, "claims": len(rows),
                        "dependencies": count, "parts": len(files)})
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
