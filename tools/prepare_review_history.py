"""Build a verified, offline coverage-history archive for inspection.

Run this file from a trusted checkout with Python -I -B. The input is an
independently captured complete Git repository. This tool cannot authenticate
a pull request, install a receipt, change review limits or issue a check.
"""

import argparse
from hashlib import file_digest, sha1, sha256
from io import FileIO
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


_REPOSITORY = "software-commons/license-index"
_COVERAGE = "registry/coverage/snapshots"
_OID = re.compile(r"[0-9a-f]{40}")
_MAX_ARCHIVE = 512 * 1024**2
_MAX_OBJECT = 256 * 1024**2
_MAX_EXPANDED = 8 * 1024**3
_MAX_OBJECTS = 500_000
_MAX_PATH_BYTES = 16 * 1024**2
_MAX_SNAPSHOT_ROWS = 100_000
_MAX_METADATA = 16 * 1024**2
_MAX_TOTAL_METADATA = 512 * 1024**2
_MAX_COMMITS_BYTES = 64 * 1024**2
_BLOCK = 1024**2


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_GRAFT_FILE=os.devnull,
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    return dict(args=["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(root),
                      "-c", "advice.graftFileDeprecated=false", *args], env=env)


def _read(root, *args):
    return subprocess.check_output(**_git(root, *args))


def _inventory(root, requests, head):
    names = []
    with subprocess.Popen(**_git(root, "rev-list", "--objects", "--no-object-names", head),
                          stdout=subprocess.PIPE) as proc:
        try:
            while line := proc.stdout.readline(44):
                name = line.rstrip(b"\r\n").decode("ascii")
                _check(len(names) < _MAX_OBJECTS and _OID.fullmatch(name), "invalid or oversized inventory")
                names.append(name)
                requests.write(name.encode() + b"\n")
            _check(proc.wait() == 0 and names and len(set(names)) == len(names), "invalid Git inventory")
        finally:
            if proc.poll() is None:
                proc.kill()
    requests.seek(0)
    return names


def _commit(data):
    header = data.partition(b"\n\n")[0]
    _check(header.count(b"\n") <= 8192, "oversized commit header")
    lines = header.split(b"\n")
    _check(lines[0].startswith(b"tree "), "missing commit tree")
    return lines[0][5:].decode(), [line[7:].decode() for line in lines if line.startswith(b"parent ")]


def _snapshots(bundle, files, commits, base, head):
    """Compare every new commit to all parents, including edits later reverted."""
    _check(base in commits and head in commits, "missing history endpoints")
    prior = set()
    pending = [base]
    while pending:
        oid = pending.pop()
        if oid not in prior:
            prior.add(oid)
            pending.extend(commits[oid][1])

    directories = {}
    contents = {}
    remaining = 256 * 1024**2
    work = 4_000_000
    path_bytes = snapshot_rows = 0

    def entries(oid):
        nonlocal remaining
        size = files[oid]["size"]
        _check(files[oid]["type"] == "tree" and size <= remaining, "coverage tree budget exceeded")
        remaining -= size
        return _entries(bundle.read("objects/" + oid))

    def at(commit):
        nonlocal work, path_bytes, snapshot_rows
        oid = commits[commit][0]
        for part in _COVERAGE.encode().split(b"/"):
            if oid not in directories:
                directories[oid] = {k: v for k, v in entries(oid).items()
                                    if k in (b"registry", b"coverage", b"snapshots")}
            item = directories[oid].get(part)
            if not item:
                return {}
            oid, mode = item
            _check(mode == b"40000", "invalid snapshot directory")
        if oid not in contents:
            rows = contents[oid] = {}
            todo = [(oid, _COVERAGE)]
            while todo:
                subtree, prefix = todo.pop()
                for name, (child, mode) in entries(subtree).items():
                    path = prefix + "/" + name.decode()
                    _check(len(path) <= 4096, "oversized coverage path")
                    # Count escaped JSON keys, including shared prefixes, before
                    # retaining paths in the traversal queue or snapshot cache.
                    path_bytes += len(_encode(path))
                    snapshot_rows += 1
                    _check(path_bytes <= _MAX_PATH_BYTES and snapshot_rows <= _MAX_SNAPSHOT_ROWS,
                           "snapshot manifest budget exceeded")
                    work -= 1 + len(path) // 64
                    _check(work >= 0, "coverage traversal budget exceeded")
                    if mode == b"40000":
                        todo.append((child, path))
                    else:
                        _check(mode in (b"100644", b"100755"), "snapshot is not a regular file")
                        rows[path] = (child, mode)
        return contents[oid]

    baseline, current = at(base), at(head)
    origins = {}
    for commit, (_, parents) in commits.items():
        if commit in prior:
            continue
        rows = at(commit)
        inherited = set()
        work -= len(rows)
        _check(work >= 0, "coverage traversal budget exceeded")
        for parent in parents:
            old = at(parent)
            work -= len(old)
            _check(work >= 0, "coverage traversal budget exceeded")
            _check(old.items() <= rows.items(), "changed coverage snapshot")
            inherited.update(old)
        for path in rows.keys() - inherited:
            if path in baseline:
                continue
            _check(path not in origins, "ambiguous snapshot origin")
            oid, _ = rows[path]
            origins[path] = dict(commit=commit, blob=oid, sha256=files[oid]["sha256"])
    _check(origins and origins.keys() == current.keys() - baseline.keys(), "expected coverage additions")
    return origins


def _copy(source, kind, size, oid, target=None):
    _check(kind in ("blob", "tree", "commit") and 0 <= size <= _MAX_OBJECT, "invalid Git object")
    identity = sha1(f"{kind} {size}\0".encode(), usedforsecurity=False)
    digest = sha256()
    remaining = size
    while remaining:
        block = source.read(min(_BLOCK, remaining))
        _check(block, "truncated Git object")
        remaining -= len(block)
        digest.update(block)
        identity.update(block)
        if target is not None:
            _check(target.write(block) == len(block), "short archive write")
    _check(identity.hexdigest() == oid, "Git object identity mismatch")
    return dict(type=kind, size=size, sha256=digest.hexdigest())


def _entry(name):
    entry = ZipInfo(name)
    entry.create_system = 3
    entry.external_attr = 0o600 << 16
    entry.compress_type = ZIP_DEFLATED
    return entry


class _Archive(FileIO):
    def write(self, data):
        _check(self.tell() + len(data) <= _MAX_ARCHIVE, "oversized history archive")
        count = super().write(data)
        _check(count == len(data), "short archive write")
        return count


def _write(root, archive, base, head):
    files = {}
    expanded = metadata = commit_bytes = 0
    with TemporaryFile() as requests, _Archive(archive, "x+") as stream, ZipFile(stream, "w") as bundle:
        names = _inventory(root, requests, head)
        with subprocess.Popen(**_git(root, "cat-file", "--batch"), stdin=requests,
                              stdout=subprocess.PIPE) as proc:
            try:
                for oid in names:
                    actual, kind, length = proc.stdout.readline(128).decode("ascii").split()
                    size = int(length)
                    if kind in ("commit", "tree"):
                        metadata += size
                        _check(size <= _MAX_METADATA and metadata <= _MAX_TOTAL_METADATA, "oversized Git metadata")
                    if kind == "commit":
                        commit_bytes += size
                        _check(commit_bytes <= _MAX_COMMITS_BYTES, "oversized Git commits")
                    expanded += size
                    _check(actual == oid and expanded <= _MAX_EXPANDED, "unexpected or oversized history")
                    with bundle.open(_entry("objects/" + oid), "w") as target:
                        files[oid] = _copy(proc.stdout, kind, size, oid, target)
                    _check(proc.stdout.read(1) == b"\n", "malformed Git batch response")
                    _check(bundle.fp.tell() <= _MAX_ARCHIVE, "oversized history archive")
                _check(not proc.stdout.read(1) and proc.wait() == 0, "incomplete Git batch")
            finally:
                if proc.poll() is None:
                    proc.kill()
    with ZipFile(archive) as bundle:
        commits = {oid: _commit(bundle.read("objects/" + oid))
                   for oid, item in files.items() if item["type"] == "commit"}
        snapshots = _snapshots(bundle, files, commits, base, head)
    with _Archive(archive, "r+") as stream, ZipFile(stream, "a") as bundle:
        manifest = dict(format="license-index-history-v1", repository="https://github.com/" + _REPOSITORY,
                        object_format="sha1", base=base, head=head, objects=files, snapshots=snapshots)
        bundle.writestr(_entry("manifest.json"), _encode(manifest))
    _check(archive.stat().st_size <= _MAX_ARCHIVE, "oversized history archive")
    return manifest


def _entries(data):
    entries = {}
    pos = 0
    while pos < len(data):
        _check(len(entries) < 250_000, "oversized tree")
        end = data.index(b"\0", pos)
        mode, name = data[pos:end].split(b" ", 1)
        pos = end + 21
        _check(pos <= len(data) and mode in (b"40000", b"100644", b"100755", b"120000")
               and name not in entries and name not in (b"", b".", b"..") and b"/" not in name,
               "invalid Git tree entry")
        entries[name] = (data[end + 1:pos].hex(), mode)
    return entries


def _verify(archive, manifest, tree):
    files = manifest["objects"]
    pending = [(manifest["head"], "commit")]
    edges = 0
    seen = set()
    commits = {}
    with ZipFile(archive) as bundle:
        _check(len(bundle.infolist()) == len(files) + 1 and
               bundle.read("manifest.json") == _encode(manifest), "history manifest mismatch")
        while pending:
            oid, kind = pending.pop()
            _check(oid in files and files[oid]["type"] == kind, "missing or mistyped Git object")
            if oid in seen:
                continue
            seen.add(oid)
            name = "objects/" + oid
            size = files[oid]["size"]
            _check(bundle.getinfo(name).file_size == size, "wrong Git object length")
            with bundle.open(name) as source:
                _check(_copy(source, kind, size, oid) == files[oid] and not source.read(1),
                       "archive content mismatch")
            if kind == "commit":
                commits[oid] = _commit(bundle.read(name))
                pending.append((commits[oid][0], "tree"))
                pending.extend((parent, "commit") for parent in commits[oid][1])
                edges += 1 + len(commits[oid][1])
            elif kind == "tree":
                children = _entries(bundle.read(name))
                edges += len(children)
                pending.extend((child, "tree" if mode == b"40000" else "blob")
                               for child, mode in children.values())
            _check(edges <= 8_000_000 and len(pending) <= 1_000_000, "history graph budget exceeded")
        _check(seen == files.keys() and manifest["base"] in commits and commits[manifest["head"]][0] == tree,
               "history closure or ancestry mismatch")
        _check(_snapshots(bundle, files, commits, manifest["base"], manifest["head"]) == manifest["snapshots"],
               "snapshot identity mismatch")


def prepare(root, output, base, head, tree):
    """Verify every reachable Git object before linking the receipt last."""
    _check(head != base and all(map(_OID.fullmatch, (base, head, tree))), "invalid history binding")
    _check(_read(root, "rev-parse", "--is-shallow-repository").strip() == b"false", "shallow repository")
    _read(root, "merge-base", "--is-ancestor", base, head)
    _check(_read(root, "rev-parse", head + "^{tree}").decode().strip() == tree, "wrong history tree")
    destination = output / (head + ".zip")
    record = output / (head + ".json")
    _check(not destination.exists() and not record.exists(), "history output already exists")
    with TemporaryDirectory(dir=output) as folder:
        archive = Path(folder) / destination.name
        manifest = _write(root, archive, base, head)
        _verify(archive, manifest, tree)
        with archive.open("rb") as source:
            digest = file_digest(source, "sha256").hexdigest()
        receipt = dict(repository=_REPOSITORY, head=head, base=base, bytes=archive.stat().st_size, sha256=digest)
        temp = Path(folder) / record.name
        temp.write_bytes(_encode(receipt))
        for path in (archive, temp):
            path.chmod(0o600)
        # Windows rename fails on an existing destination. On POSIX use
        # exclusive hard links because rename can replace another receipt.
        publish = os.rename if os.name == "nt" else os.link
        publish(archive, destination)
        # Never unlink a public path after a collision. A ZIP alone is unreceipted.
        publish(temp, record)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    for field in ("base", "head", "tree"):
        parser.add_argument(field)
    print(json.dumps(prepare(**vars(parser.parse_args())), sort_keys=True))
