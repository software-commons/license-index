"""Check frozen SCES inputs for local preflight. Does not authorize an SCES format or release."""
from hashlib import sha256

from tools.qualification import _KEY, _blob_hash, _canonical, _exact_file, _matches
from tools.records import decode, require


# Proposed multipart layout. The pinned policy remains the production gate.
_CLAIM_PART_BYTES = 96 * 1024 * 1024


def _claim_paths(name, count):
    require(_matches(_KEY, name) and 1 <= count <= 9999, "invalid SCES claim file set")
    stem = f"sces/releases/{name}/claims"
    if count == 1:
        return [stem + ".json"]
    return [f"{stem}-{n:04d}.json" for n in range(1, count + 1)]


def read_release(root, name):
    """Return report, ordered claims and exact Git identities for history comparison."""
    require(_matches(_KEY, name), "invalid SCES release name")
    root = root.resolve()
    directory = f"sces/releases/{name}"
    report_path = directory + "/qualification.json"
    raw = _exact_file(root / report_path)
    report = decode(raw)
    require(isinstance(report, dict) and report.get("release") == name
            and isinstance(report.get("artifacts"), list), "invalid SCES release report")
    artifacts = report["artifacts"]
    paths = _claim_paths(name, len(artifacts))
    require({p.relative_to(root).as_posix() for p in (root / directory).iterdir()}
            == {report_path, *paths}, "incomplete or mixed SCES release files")
    identities = {report_path: _blob_hash(raw, "sha1")}
    rows = []
    previous = None
    for path, item in zip(paths, artifacts, strict=True):
        require(isinstance(item, dict) and item.get("path") == path,
                "SCES claim artifacts missing or out of order")
        data = _exact_file(root / path)
        require(item == {"path": path, "sha256": sha256(data).hexdigest()},
                "SCES claims artifact digest mismatch")
        group = decode(data)
        require(isinstance(group, list) and group and data == _canonical(group),
                "noncanonical SCES claim payload")
        if len(paths) > 1:
            # The comma plus the first row takes precisely its canonical length including LF.
            require(len(data) <= _CLAIM_PART_BYTES and (
                previous is None or previous + len(_canonical(group[0])) > _CLAIM_PART_BYTES),
                "SCES claims have noncanonical part boundaries")
        previous = len(data)
        identities[path] = _blob_hash(data, "sha1")
        rows.extend(group)
    refs = []
    for row in rows:
        require(isinstance(row, dict) and row.keys() == {"claim", "dependencies"}
                and isinstance(row["claim"], dict) and isinstance(row["dependencies"], list),
                "invalid SCES claim payload")
        claim = row["claim"]
        require(claim.get("kind") == "claim" and _matches(_KEY, claim.get("id"))
                and type(claim.get("revision")) is int and claim["revision"] > 0
                and (not refs or refs[-1]["id"] < claim["id"]), "invalid or unordered claim")
        refs.append({key: claim[key] for key in ("kind", "id", "revision")})
    require(_canonical(refs) == _canonical(report.get("claims")), "SCES claim identity mismatch")
    return report, rows, identities
