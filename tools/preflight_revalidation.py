"""Plan SCES support revalidation at an immutable revision without issuing a decision."""

import argparse
from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from .qualification import DATASET, SCHEMA_VERSION, _KEY, _blob_hash, _claim_key, _git, _git_blobs
from .records import DATA_COMMIT, DataError, decode, encode, require
from .review_evidence import (
    _SUPPORT, _bind_base_qualification, _key, _qualification_identity, _record_path, _revalidation_time,
)


def _rows(root, source):
    """Read frozen records in bounded batches, including unselected premises."""
    sections = ["sces/records/" + name for name in ("source", "claim", "dependency")]
    items = list(_git_blobs(root, source, *sections).items())
    for start in range(0, len(items), 4096):
        batch = items[start:start + 4096]
        request = "".join(oid + "\n" for _, oid in batch).encode("ascii")
        stream = BytesIO(_git(root, "cat-file", "--batch", input_data=request))
        for name, oid in batch:
            header = stream.readline().split()
            require(len(header) == 3 and header[:2] == [oid.encode("ascii"), b"blob"]
                    and header[2].isdigit(), f"missing or unexpected SCES blob for {name}")
            raw = stream.read(int(header[2]))
            require(stream.read(1) == b"\n" and _blob_hash(raw, "sha1") == oid,
                    f"SCES blob mismatch for {name}")
            row = decode(raw)
            require(_record_path(_key(row, "claim", "source", "dependency")) == name,
                    f"wrong SCES identity for {name}")
            yield row
        require(not stream.read(1), "unexpected Git batch output")


def impact(selection, records, through=None):
    """Return due records and the selected claims that rely on any of them."""
    selected = {_key(row, "claim") for row in selection}
    require(selected and len(selected) == len(selection), "empty or duplicate selected claims")
    dates = {}
    parents = defaultdict(set)
    for row in records:
        key = _key(row, "claim", "source", "dependency")
        if key[0] == "dependency":
            if row["relation"] in _SUPPORT:
                parents[_key(row["claim"], "claim")].add(_key(row["basis"], "claim", "source"))
            else:
                require(row["relation"] in {"context", "counterevidence"}, "unknown SCES relation")
            continue
        require(key not in dates, f"duplicate record {key}")
        dates[key] = row["revalidation"]["due"]
        if key[0] == "source":
            parents[key].update(_key(ref, "source") for ref in row["upstream"])

    closure = {}
    pending = list(selected)
    while pending:
        key = pending.pop()
        if key in closure:
            continue
        require(key in dates, f"missing supporting revision {key}")
        require(key[0] == "source" or parents[key], f"no support for {key}")
        _revalidation_time(dates[key])
        closure[key] = parents[key]
        pending.extend(parents[key])

    first = min(dates[key] for key in closure)
    through = first if through is None else through
    _revalidation_time(through)
    due = {key for key in closure if dates[key] <= through}
    affected = set(due)
    try:
        for key in TopologicalSorter(closure).static_order():
            if not affected.isdisjoint(closure[key]):
                affected.add(key)
    except CycleError as exc:
        raise DataError("cyclic SCES support graph") from exc

    def role(key):
        return "selected" if key in selected else "source" if key[0] == "source" else "premise"

    return {
        "selected": len(selected), "supporting_closure": len(closure), "first_due": first,
        "through_inclusive": through, "timeline": Counter(dates[key] for key in closure),
        "due": [{"path": _record_path(key), "role": role(key), "due": dates[key]} for key in sorted(due)],
        "affected_selected": [_record_path(key) for key in sorted(selected & affected)],
    }


def preflight(root, commit, through=None):
    require(DATA_COMMIT.fullmatch(commit), "use a full 40-character Git commit")
    if through is not None:
        _revalidation_time(through)
    require(_git(root, "cat-file", "-t", commit).strip() == b"commit", "expected an exact commit")
    raw = _git(root, "cat-file", "blob", commit + ":sces/publication.json")
    selection = decode(raw)
    slug = selection["release"]
    require(_KEY.fullmatch(slug), "invalid SCES release")
    payload = _git(root, "cat-file", "blob", f"{commit}:sces/releases/{slug}/qualification.json")
    report = decode(payload)
    _qualification_identity(report, slug)
    require(selection["dataset"] == DATASET and selection["schema_version"] == SCHEMA_VERSION,
            "unexpected selection dataset or schema")
    _bind_base_qualification(report, selection, raw)
    claims, selected = report["claims"], selection["claims"]
    count = report["coverage"]["selected"]
    # Python equality alone treats JSON true and 1.0 as integer 1.
    require(isinstance(claims, list) and isinstance(selected, list)
            and type(count) is int and count == len(selected) == len(claims)
            and all(_claim_key(a) == _claim_key(b) for a, b in zip(claims, selected)),
            "report and selected claims differ")
    source = selection["source_commit"]
    require(DATA_COMMIT.fullmatch(source), "invalid frozen source")
    _git(root, "merge-base", "--is-ancestor", source, commit)
    return {
        "scope": "Frozen support inventory only. No qualification, renewal or release authorization.",
        "commit": commit, "release": slug, "source_commit": source,
        "selection_sha256": sha256(raw).hexdigest(), "report_sha256": sha256(payload).hexdigest(),
        **impact(selection["claims"], _rows(root, source), through),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="full Git commit containing the selection")
    parser.add_argument("--through", help="inclusive UTC cutoff YYYY-MM-DDTHH:MM:SSZ (default: first due)")
    args = parser.parse_args()
    try:
        result = preflight(Path.cwd(), args.commit, args.through)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))
    print(encode(result).decode("utf-8"), end="")


if __name__ == "__main__":
    main()
