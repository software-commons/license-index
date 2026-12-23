"""Check frozen SCES inputs for local preflight. Does not authorize an SCES format or release."""
import re

from tools.qualification import (
    PROPOSED_PARTS_POLICY, _KEY, _blob_hash, _claim_paths, _exact_file, _matches, _read_claim_artifacts,
)
from tools.records import decode, require


def matches_adoption(report, manifest):
    pin = report.get("policy_sha256")
    return (isinstance(manifest, dict) and isinstance(pin, str)
            and re.fullmatch("[0-9a-f]{64}", pin) is not None and manifest.get("policy_sha256") == pin)


def preflight_claim_paths(name, report):
    """Accept numbered files only under the pinned migration proposal."""
    paths = _claim_paths(name, len(report["artifacts"]))
    require(len(paths) == 1 or report.get("policy_sha256") == PROPOSED_PARTS_POLICY,
            f"unexpected numbered claims: {name}")
    return paths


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
    paths = preflight_claim_paths(name, report)
    require({p.relative_to(root).as_posix() for p in (root / directory).iterdir()}
            == {report_path, *paths}, "incomplete or mixed SCES release files")
    identities = {report_path: _blob_hash(raw, "sha1")}

    def read_blob(path):
        data = _exact_file(root / path)
        identities[path] = _blob_hash(data, "sha1")
        return data

    rows = _read_claim_artifacts(report, paths, read_blob,
                                 limit_single=report.get("policy_sha256") == PROPOSED_PARTS_POLICY)
    return report, rows, identities
