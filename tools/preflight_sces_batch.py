"""Fast structural preflight for an SCES cohort; never substitutes for the pinned validator."""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys


def inspect(root: Path, claim_refs: list[str]) -> dict:
    records = {}
    revisions = defaultdict(set)
    malformed = []
    for path in sorted((root / "sces/records").rglob("*.json")):
        try:
            row = json.loads(path.read_bytes())
            identity = (row["kind"], row["id"], row["revision"])
            expected = root / "sces/records" / row["kind"] / f"{row['id']}--{row['revision']}.json"
            if path != expected or identity in records:
                malformed.append(path.relative_to(root).as_posix())
            records[identity] = row
            revisions[identity[:2]].add(identity[2])
        except (ValueError, KeyError, TypeError):
            malformed.append(path.relative_to(root).as_posix())
    gaps = [{"kind": kind, "id": identifier, "revisions": sorted(values)}
            for (kind, identifier), values in sorted(revisions.items())
            if min(values) != 1 or max(values) != len(values)]
    runs = {}
    run_conflicts = []
    for identity, row in sorted(records.items()):
        if identity[0] != "verification" or not isinstance(row.get("run"), dict):
            continue
        run = row["run"]
        execution = run.get("execution")
        if execution in runs and runs[execution][0] != run:
            run_conflicts.append({"execution": execution,
                                  "first": runs[execution][1],
                                  "other": row["id"]})
        elif execution not in runs:
            runs[execution] = (run, row["id"])
    traces = {}
    for identity, row in records.items():
        if identity[0] == "verification":
            descriptor = row.get("run", {}).get("trace", {})
            if isinstance(descriptor, dict) and "path" in descriptor:
                traces[descriptor["path"]] = descriptor.get("sha256")
    trace_errors = []
    for relative, expected_digest in sorted(traces.items()):
        path = root / relative
        if not path.is_file():
            trace_errors.append({"path": relative, "error": "missing"})
            continue
        payload = path.read_bytes()
        if sha256(payload).hexdigest() != expected_digest:
            trace_errors.append({"path": relative, "error": "digest"})
        lines = payload.splitlines()
        if not lines:
            trace_errors.append({"path": relative, "error": "empty"})
        for index, line in enumerate(lines, 1):
            try:
                json.loads(line)
            except (ValueError, UnicodeError):
                trace_errors.append({"path": relative, "error": "jsonl", "line": index})
                break
    support_edges = defaultdict(list)
    for identity, row in records.items():
        if identity[0] == "dependency" and row.get("relation") in {
                "support", "corroboration", "premise"}:
            target = row.get("claim", {})
            support_edges[(target.get("kind"), target.get("id"),
                           target.get("revision"))].append(row)
    scope_mismatches = []
    missing_reproduction = []
    missing_claims = []
    missing_dispositions = []
    checked = []
    for ref in claim_refs:
        identifier, separator, revision_text = ref.rpartition("@")
        if not separator or not revision_text.isdecimal():
            missing_claims.append(ref)
            continue
        revision = int(revision_text)
        claim = records.get(("claim", identifier, revision))
        if claim is None:
            missing_claims.append(ref)
            continue
        checked.append(ref)
        for edge in support_edges[("claim", identifier, revision)]:
            basis_ref = edge.get("basis", {})
            basis = records.get((basis_ref.get("kind"), basis_ref.get("id"),
                                 basis_ref.get("revision")))
            if basis is None:
                continue
            required_scope = basis.get("scope", {})
            mismatched = [name for name, value in required_scope.items()
                          if claim.get("scope", {}).get(name) != value]
            if mismatched:
                scope_mismatches.append({"claim": ref, "edge": edge["id"],
                                         "dimensions": sorted(mismatched)})
        matching = [row for (kind, _, _), row in records.items()
                    if kind == "disposition" and row.get("target")
                    == {"kind": "claim", "id": identifier, "revision": revision}
                    and row.get("evidence") == "supported"
                    and row.get("verification") == "independently-reviewed"]
        if len(matching) != 1:
            missing_dispositions.append(ref)
            continue
        review_ref = matching[0]["review"]
        review = records.get(("verification", review_ref["id"], review_ref["revision"]))
        if review is None or review.get("claim") != {"kind": "claim", "id": identifier,
                                                      "revision": revision}:
            missing_dispositions.append(ref)
            continue
        if "method" in claim and review.get("reproduction", {}).get("result") not in {
                "reproduced", "infeasible"}:
            missing_reproduction.append(ref)
    return {
        "records": len(records),
        "claims_checked": checked,
        "malformed": malformed,
        "revision_gaps": gaps,
        "run_identity_conflicts": run_conflicts,
        "trace_jsonl_errors": trace_errors,
        "scope_mismatches": scope_mismatches,
        "missing_claims": missing_claims,
        "missing_supported_review": missing_dispositions,
        "missing_reproduction": missing_reproduction,
        "authoritative": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--claim", action="append", default=[], metavar="ID@REV")
    args = parser.parse_args(argv)
    result = inspect(args.root.resolve(), args.claim)
    print(json.dumps(result, sort_keys=True))
    return int(any(result[name] for name in (
        "malformed", "revision_gaps", "run_identity_conflicts", "trace_jsonl_errors", "scope_mismatches", "missing_claims", "missing_supported_review",
        "missing_reproduction")))


if __name__ == "__main__":
    sys.exit(main())
