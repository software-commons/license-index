"""Offline transport preflight for two local commits. Never issues a review decision."""

import argparse
from contextlib import ExitStack, contextmanager
from hashlib import sha1, sha256
import json
from mmap import ACCESS_READ, mmap
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile
from threading import Timer

from .records import DATA_COMMIT, require
from .review_payload import CapturedFile, check_patch_capacity, payload_digest
from .review_evidence import _MAX_BLOB, _MAX_EVIDENCE, _MAX_INVENTORY, _MAX_REGISTRY_BYTES, _TREE_PATH
from .review_snapshot import MAX_DIFF_BYTES, _isolated_git_environment


# Bounded stream ceilings. Legacy capture keeps its own smaller limits.
_MAX_OBJECTS = 500_000
_MAX_TREE_BYTES = 64 * 1024**2
_MAX_PATCH_BYTES = 640 * 1024**2
_MAX_STREAM_BYTES = 2 * 1024**3
_MAX_PATH = 4096


@contextmanager
def _git_stream(root, *args, source=None):
    env = _isolated_git_environment()
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    process = subprocess.Popen(
        ["git", "--no-pager", "-C", str(root), *args], env=env,
        stdin=source if source is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    timer = Timer(300, process.kill)
    timer.start()
    try:
        with process.stdout as stream:
            yield stream
        require(process.wait() == 0, "Git failed or timed out during local capture")
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
        process.wait()
        timer.join()


def _capture(raw, spool, size, limit):
    """Frame the byte stream without interpreting boundaries as record delimiters."""
    total = 0
    chunks = []
    digest = sha256()
    while data := raw.read(min(size, limit - total + 1)):
        total += len(data)
        require(total <= limit, "offline capture budget exceeded")
        require(spool.write(data) == len(data), "short offline capture write")
        chunks.append([len(data), sha256(data).hexdigest()])
        digest.update(data)
    return {"bytes": total, "sha256": digest.hexdigest(), "chunks": chunks}


def _verify(spool, receipt, size):
    """Reassemble in receipt order. Reject missing, altered or surplus data."""
    spool.seek(0)
    total = 0
    digest = sha256()
    for length, checksum in receipt["chunks"]:
        require(0 < length == min(size, receipt["bytes"] - total), "invalid chunk boundary")
        data = spool.read(length)
        require(len(data) == length and sha256(data).hexdigest() == checksum,
                "short or altered capture chunk")
        digest.update(data)
        total += length
    require(not spool.read(1) and total == receipt["bytes"]
            and digest.hexdigest() == receipt["sha256"], "capture stream mismatch")
    spool.seek(0)


def _inventory(stream, objects, paths=None):
    pending = b""
    names = set()
    while data := stream.read(65536):
        *rows, pending = (pending + data).split(b"\0")
        require(len(pending) <= _MAX_PATH + 64, "oversized SCES inventory entry")
        for row in rows:
            match = re.fullmatch(rb"100644 blob ([0-9a-f]{40})\t([^\0]+)", row)
            require(match is not None, "expected regular SCES Git blob")
            name = match[2].decode("ascii")
            folded = name.casefold()
            require(folded != "sces/publication.json" or name == folded, "invalid SCES publication path")
            require(not folded.startswith(("sces/releases/", "sces/advisories/")) or
                    name.startswith(("sces/releases/", "sces/advisories/")), "invalid SCES history path")
            require(not folded.startswith("sces/publication.json/"), "SCES publication must be a file")
            require(folded not in {"sces/releases", "sces/advisories", "sces/records", "sces/artifacts"},
                    "reserved SCES directory occupied by a blob")
            require(len(name) <= _MAX_PATH and _TREE_PATH.fullmatch(name) and folded not in names,
                    "unsafe or duplicate SCES path")
            names.add(folded)
            objects.add(match[1])
            if paths is not None:
                paths[name] = match[1]
            require(len(names) <= _MAX_OBJECTS and len(objects) <= _MAX_OBJECTS,
                    "offline object count limit exceeded")
    require(not pending, "truncated SCES inventory")
    return len(names)


def _check_objects(stream, ordered):
    """Bind every complete batch response to its requested Git object."""
    index = {}
    for oid in ordered:
        header = re.fullmatch(rb"([0-9a-f]{40}) blob ([0-9]{1,10})\n", stream.readline(80))
        require(header is not None and header[1] == oid, "missing or reordered SCES object")
        remaining = int(header[2])
        offset = stream.tell()
        checksum = sha256()
        require(remaining <= _MAX_STREAM_BYTES, "oversized SCES object")
        digest = sha1(b"blob " + header[2] + b"\0", usedforsecurity=False)
        while remaining:
            data = stream.read(min(_MAX_BLOB, remaining))
            require(data, "truncated SCES object")
            digest.update(data)
            checksum.update(data)
            remaining -= len(data)
        require(stream.read(1) == b"\n" and digest.hexdigest().encode("ascii") == oid,
                "SCES object identity mismatch")
        index[oid] = (offset, int(header[2]), checksum.hexdigest())
    require(not stream.read(1), "surplus SCES objects")
    return index


def _handoff_digest(evidence):
    """Stream the flat path-to-hex map in records.encode order, rechecking each payload."""
    digest = sha256(b"{")
    separator = b"\n  "
    for path in sorted(evidence):
        digest.update(separator)
        digest.update(json.encoder.encode_basestring(path).encode("utf-8"))
        digest.update(b': "')
        digest.update(payload_digest(evidence[path]).encode("ascii"))
        digest.update(b'"')
        separator = b",\n  "
    digest.update(b"\n}\n" if evidence else b"}\n")
    return digest.hexdigest()


def _registry_charges(trees, index, evidence):
    """Mirror issuer record accounting using already verified object sizes."""
    # _registry computes uncached paths before each scan. Repeated objects
    # within one tree count per path, while the second scan reuses the first.
    current = trees["candidate"]
    scanned = {oid for path, oid in current.items() if path.startswith("sces/records/")}
    candidate = sum(index[oid][1] for path, oid in current.items() if path.startswith("sces/records/"))
    frozen = sum(index[oid][1] for path, oid in trees["frozen"].items()
                 if path.startswith("sces/records/") and oid not in scanned)
    # _SelectedRecords.load charges both closures, including cached frozen
    # bytes. The staged set conservatively counts any extra affected claims
    # included for review alongside the two identical selected closures.
    selected = sum(file.size for path, file in evidence.items() if path.startswith("sces/records/"))
    return {"candidate_scan": candidate, "frozen_scan": frozen,
            "candidate_closure": selected, "frozen_closure": selected}


def _inventory_bytes(paths, prefixes):
    # Exact ls-tree -r -z wire format after _inventory has verified mode,
    # object type, ASCII names and SHA-1 widths.
    header = len(b"100644 blob " + b"0" * 40 + b"\t\0")
    return sum(header + len(path) for path in paths if path.startswith(prefixes))


def _tree_receipt(root, revision, objects, paths):
    with _git_stream(root, "cat-file", "-t", revision) as raw:
        require(raw.read(16) == b"commit\n", "expected a Git commit")
    with TemporaryFile() as spool:
        with _git_stream(root, "ls-tree", "-r", "-z", revision, "--", "sces") as raw:
            receipt = _capture(raw, spool, _MAX_INVENTORY, _MAX_TREE_BYTES)
        _verify(spool, receipt, _MAX_INVENTORY)
        receipt["paths"] = _inventory(spool, objects, paths)
    return receipt


def inventory_capacity(root, candidate):
    """Measure an active candidate's mandatory listing before expensive graph work."""
    from .review_evidence import _selection_tree
    require(DATA_COMMIT.fullmatch(candidate), "supply a full Git commit ID")
    paths = {}
    receipt = _tree_receipt(root, candidate, set(), paths)
    require(_selection_tree(root, candidate), "inventory capacity requires an active selection file")
    records = _inventory_bytes(paths, "sces/records/")
    history = _inventory_bytes(paths, ("sces/releases/", "sces/advisories/"))
    artifacts = _inventory_bytes(paths, "sces/artifacts/")
    return {"authoritative": False, "scope": "candidate listing only", "candidate": candidate,
            "inventory": receipt, "listing_bytes": {
                "records": records, "history": history, "artifacts": artifacts,
                "other": receipt["bytes"] - records - history - artifacts},
            "local_inventory_limit": _MAX_INVENTORY,
            "excess": max(0, receipt["bytes"] - _MAX_INVENTORY),
            "records_alone_excess": max(0, records - _MAX_INVENTORY)}


def _issuer_size_checks(streams, evidence, registry_charges=None, *, trees=None):
    """Report necessary size checks only. This never grants review authority."""
    measurements = [
        ("candidate_inventory", streams["candidate"]["bytes"], _MAX_INVENTORY),
        ("patch", streams["patch"]["bytes"], MAX_DIFF_BYTES),
    ]
    if registry_charges is not None:
        measurements.append(("registry_processing", sum(registry_charges.values()), _MAX_REGISTRY_BYTES))
    if trees is not None:
        history = ("sces/releases/", "sces/advisories/")
        for name in ("base", "candidate"):
            measurements.append((name + "_history_inventory", _inventory_bytes(trees[name], history),
                                 _MAX_INVENTORY))
        frozen = trees.get("frozen", {})
        # The issuer retrieves the adoption file, records and artifacts only.
        inputs = (p for p in frozen if p == "sces/adoption.json" or
                  p.startswith(("sces/records/", "sces/artifacts/")))
        measurements.append(("frozen_input_inventory", _inventory_bytes(inputs, "sces/"), _MAX_INVENTORY))
    if evidence:
        sizes = [file.size for file in evidence.values()]
        # Distinguish limits that would still fail after splitting every
        # release file. Subtotals overlap the full evidence measurement.
        inputs = [file.size for path, file in evidence.items()
                  if path == "sces/adoption.json" or path.startswith(("sces/records/", "sces/artifacts/"))]
        if inputs:
            measurements.extend([("selected_inputs", sum(inputs), _MAX_EVIDENCE),
                                 ("largest_selected_input", max(inputs), _MAX_BLOB)])
        measurements.extend([
            ("largest_selected_blob", max(sizes), _MAX_BLOB),
            ("selected_evidence", sum(sizes), _MAX_EVIDENCE),
        ])
    return {name: {"bytes": size, "limit": limit, "excess": max(0, size - limit)}
            for name, size, limit in measurements}


@contextmanager
def open_capture(root, base, candidate, *, check_selection=False, proposed_parts=False):
    """Keep private mappings live only while an offline consumer reads the verified inputs."""
    with ExitStack() as stack:
        yield _capture_inputs(stack, root, base, candidate, check_selection, proposed_parts)


def _capture_inputs(stack, root, base, candidate, check_selection, proposed_parts):
    require(not proposed_parts or check_selection, "proposed parts require a selection check")
    require(DATA_COMMIT.fullmatch(base) and DATA_COMMIT.fullmatch(candidate) and base != candidate,
            "supply distinct full Git commit IDs")
    objects = set()
    streams = {}
    trees = {}
    revisions = [("base", base), ("candidate", candidate)]
    source = None
    if check_selection:
        from .preflight_review_graph import frozen_source, inspect_selection
        from .review_evidence import _selection_tree
        # Recursive listings omit empty trees at the exact selection path.
        _selection_tree(root, base)
        source = frozen_source(root, candidate)
        if source is not None:
            revisions.append(("frozen", source))
    for label, revision in revisions:
        paths = {} if check_selection else None
        streams[label] = _tree_receipt(root, revision, objects, paths)
        if paths is not None:
            if label == "base":
                paths = {k: v for k, v in paths.items()
                         if k.startswith(("sces/releases/", "sces/advisories/")) or k == "sces/publication.json"}
            trees[label] = paths
    ordered = sorted(objects)
    del objects
    require(ordered, "no SCES objects to compare")
    spool = stack.enter_context(TemporaryFile())
    evidence = {}
    with TemporaryFile() as request:
        for oid in ordered:
            request.write(oid + b"\n")
        request.seek(0)
        with _git_stream(root, "cat-file", "--batch", source=request) as raw:
            receipt = _capture(raw, spool, _MAX_EVIDENCE, _MAX_STREAM_BYTES)
        _verify(spool, receipt, _MAX_EVIDENCE)
        index = _check_objects(spool, ordered)
        distinct_blobs = len(ordered)
        del ordered
        extra = {}
        if check_selection:
            objects_map = stack.enter_context(mmap(spool.fileno(), 0, access=ACCESS_READ))
            extra["selection"], evidence = inspect_selection(objects_map, index, trees, source,
                                                             proposed_parts=proposed_parts)
            if source is not None:
                extra["registry_charges"] = _registry_charges(trees, index, evidence)
            del index
            extra["handoff"] = {"files": len(evidence), "bytes": sum(blob.size for blob in evidence.values()),
                                "sces_evidence_sha256": _handoff_digest(evidence)}
        streams["objects"] = receipt
    patch_spool = stack.enter_context(TemporaryFile())
    with _git_stream(root, "-c", "core.quotePath=true", "diff", "--no-ext-diff", "--no-textconv",
                     "--no-color", "--no-relative", "--no-renames", "--binary", "--full-index",
                     "--src-prefix=a/", "--dst-prefix=b/", "--ignore-submodules=none",
                     "--diff-algorithm=myers", "--no-indent-heuristic", base, candidate, "--") as raw:
        receipt = _capture(raw, patch_spool, MAX_DIFF_BYTES, _MAX_PATCH_BYTES)
    require(receipt["bytes"], "empty candidate diff")
    _verify(patch_spool, receipt, MAX_DIFF_BYTES)
    streams["patch"] = receipt
    patch_map = stack.enter_context(mmap(patch_spool.fileno(), 0, access=ACCESS_READ))
    patch = CapturedFile(patch_map, 0, receipt["bytes"], receipt["sha256"])
    check_patch_capacity(patch, len(evidence))
    if check_selection:
        extra["capacity_v1"] = {
            **extra["selection"]["capacity_v1"], "distinct_blobs": distinct_blobs,
            "object_count_limit": _MAX_OBJECTS, "handoff_bytes": extra["handoff"]["bytes"],
            "handoff_files": len(evidence), "selected_inputs_bytes": extra["selection"]["input_bytes"],
            "largest_selected_blob": max((file.size for file in evidence.values()), default=0),
            "streams": {name: {"bytes": item["bytes"], "limit": (
                _MAX_PATCH_BYTES if name == "patch" else _MAX_STREAM_BYTES if name == "objects" else _MAX_TREE_BYTES)}
                        for name, item in streams.items()}}
    scope = "local byte transport and active selection" if check_selection else "local byte transport only"
    if check_selection and source is None:
        scope = "local byte transport and withdrawal"
    return {"authoritative": False, "scope": scope,
            "base": base, "candidate": candidate, "distinct_blobs": distinct_blobs, "streams": streams,
            "issuer_size_check_basis": "local review_evidence and review_snapshot constants only",
            "issuer_size_checks": _issuer_size_checks(
                streams, evidence, extra.get("registry_charges"), trees=trees if check_selection else None),
            **extra}, evidence, patch


def inspect(root, base, candidate, *, check_selection=False, proposed_parts=False):
    with open_capture(root, base, candidate, check_selection=check_selection,
                      proposed_parts=proposed_parts) as (receipt, _, _patch):
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--base")
    parser.add_argument("--inventory-only", action="store_true",
                        help="measure the active candidate listing only, without a base, patch or evidence review")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--check-selection", action="store_true",
                        help="check a withdrawal or compare active evidence against its committed source")
    parser.add_argument("--proposed-parts", action="store_true",
                        help="rehearse only the pinned multipart proposal with --check-selection")
    args = parser.parse_args()
    try:
        if args.inventory_only:
            require(args.base is None and not args.check_selection and not args.proposed_parts,
                    "--inventory-only cannot check a base, selection or proposed policy")
            result = inventory_capacity(args.root.resolve(), args.candidate)
            print(json.dumps(result, sort_keys=True))
            return
        require(args.base, "--base is required for a full preflight")
        print(json.dumps(inspect(args.root.resolve(), args.base, args.candidate,
                                 check_selection=args.check_selection,
                                 proposed_parts=args.proposed_parts), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
