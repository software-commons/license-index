"""Run the pinned SCES policy with one Git blob transport per validation.

The policy's own Registry and checks execute unchanged. Only its repeated
Git show COMMIT:path reads of regular blobs use Git's batch protocol.
"""

from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import re
import runpy
import subprocess


_EXACT_BLOB = re.compile(r"[0-9a-f]{40}:[^\r\n\x00]+\Z")
_POLICY_TREES = (
    ("--", "sces/adoption.json", "sces/records", "sces/artifacts"),
    ("--", "sces/records", "sces/artifacts", "sces/releases", "sces/advisories"),
)


class BatchGit:
    def __init__(self, root, original):
        self.root = Path(root).resolve()
        self.original = original
        self.process = None
        self.index_commit = None
        self.object_ids = {}

    def __call__(self, root, *args):
        if Path(root).resolve() != self.root:
            return self.original(root, *args)
        if (len(args) >= 5 and args[:4] == ("ls-tree", "-r", "-z", "--name-only")
                and re.fullmatch(r"[0-9a-f]{40}", args[4])
                and args[5:] in _POLICY_TREES):
            # Rebuild on every history or pin scan. Return the original listing
            # unchanged and check the additional tree traversal against it.
            self.index_commit = None
            self.object_ids = {}
            names = self.original(root, *args)
            listing = self.original(root, "ls-tree", "-r", "-z", *args[4:])
            paths = bytearray()
            for line in listing.split(b"\0")[:-1]:
                metadata, path = line.split(b"\t", 1)
                paths.extend(path + b"\0")
                mode, kind, oid = metadata.split()
                if mode == b"100644" and kind == b"blob" and re.fullmatch(rb"[0-9a-f]{40}", oid):
                    if path in self.object_ids:
                        raise RuntimeError("duplicate SCES tree entry")
                    self.object_ids[path] = oid.decode("ascii")
            if paths != names or (listing and not listing.endswith(b"\0")):
                raise RuntimeError("inconsistent SCES Git tree listing")
            self.index_commit = args[4]
            return names
        if len(args) != 2 or args[0] != "show" or not _EXACT_BLOB.fullmatch(args[1]):
            return self.original(root, *args)
        commit, path = args[1].split(":", 1)
        if commit == self.index_commit:
            oid = self.object_ids.get(path.encode("utf-8"))
            if oid is not None:
                # The commit tree binds the path to this ID. Read the blob
                # again on every call, including the second policy build.
                data = self.blob(oid)
                digest = hashlib.sha1(f"blob {len(data)}\0".encode("ascii"), usedforsecurity=False)
                digest.update(data)
                if digest.hexdigest() != oid:
                    raise RuntimeError(f"Git blob identity mismatch for {args[1]!r}")
                return data
        return self.blob(args[1])

    def blob(self, expression):
        if self.process is None:
            self.process = subprocess.Popen(
                ["git", "-C", str(self.root), "cat-file", "--batch"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
        process = self.process
        process.stdin.write(expression.encode("utf-8") + b"\n")
        process.stdin.flush()
        header = process.stdout.readline()
        fields = header.split()
        if len(fields) == 2 and fields[1] == b"missing":
            if ":" not in expression:
                raise RuntimeError("missing indexed Git blob")
            return self.original(self.root, "show", expression)
        if (len(fields) != 3 or fields[1] != b"blob" or not fields[2].isdigit()
                or not re.fullmatch(rb"[0-9a-f]{40}", fields[0])):
            raise RuntimeError(f"invalid Git batch response for {expression!r}")
        if ":" not in expression and fields[0] != expression.encode("ascii"):
            raise RuntimeError("unexpected indexed Git blob")
        length = int(fields[2])
        content = process.stdout.read(length)
        if len(content) != length or process.stdout.read(1) != b"\n":
            raise RuntimeError(f"truncated Git batch blob for {expression!r}")
        return content

    def close(self):
        if self.process is not None:
            self.process.stdin.close()
            self.process.stdout.close()
            code = self.process.wait()
            if code != 0:
                raise RuntimeError(f"Git batch reader exited {code}")


def preflight_release_base(root, base):
    """Reject a stale base before the pinned policy scans the full registry."""
    root = Path(root).resolve()
    selection = json.loads((root / "sces/publication.json").read_bytes())
    committed = subprocess.run(
        ["git", "-C", str(root), "ls-tree", "-r", "--name-only", base, "--", "sces/releases"],
        capture_output=True, check=True,
    ).stdout.decode("utf-8").splitlines()
    known = {path.split("/")[2] for path in committed if path.startswith("sces/releases/")}
    present = {path.parent.name for path in (root / "sces/releases").glob("*/qualification.json")}
    missing = present - known - {selection["release"]}
    if missing:
        raise ValueError(f"history base omits existing releases: {', '.join(sorted(missing))}")


def session_receipt(registry, policy):
    """Bound a live projection to the supporting lineage checked by SCES."""
    selected = registry.files.get("sces/publication.json")
    if selected is None:
        raise ValueError("no active SCES-qualified release")
    selection = json.loads(selected)
    report = registry.files[f"sces/releases/{selection['release']}/qualification.json"]
    key = policy["key"]
    pending = [key(ref) for ref in selection["claims"]]
    visited = set()
    earliest = None
    while pending:
        identity = pending.pop()
        if identity in visited:
            continue
        visited.add(identity)
        record = registry.records[identity]
        due = record["revalidation"]["due"]
        # Both pinned layouts use fixed-width UTC timestamps.
        if earliest is None or due < earliest:
            earliest = due
        if identity[0] == "claim" and identity in registry.active_reviews:
            pending.extend(key(edge["basis"]) for edge in registry.edges[identity]
                           if edge["relation"] in policy["SUPPORT"])
        elif identity[0] == "source":
            pending.extend(key(parent) for parent in record["upstream"])
        else:
            raise ValueError("unexpected or unreviewed supporting evidence")
    return {"selection": hashlib.sha256(selected).hexdigest(),
            "report": hashlib.sha256(report).hexdigest(), "deadline": earliest}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("repository")
    parser.add_argument("expected_policy")
    parser.add_argument("base")
    parser.add_argument("timestamp", help="historical Unix seconds, or - for current UTC")
    parser.add_argument("--write-build", action="store_true", help="ask the pinned policy to write a qualified publication bundle")
    parser.add_argument("--session-deadline", action="store_true")
    args = parser.parse_args(argv)
    if args.session_deadline and (args.write_build or args.timestamp != "-"):
        parser.error("session deadlines require current read-only validation")
    if args.write_build and args.base:
        preflight_release_base(args.root, args.base)
    policy = runpy.run_path(str(args.validator))
    if policy["policy_bundle"]() != args.expected_policy:
        raise ValueError("SCES policy differs from the adopted digest")
    namespace = policy["Registry"].check_history.__globals__
    original_git = namespace["git"]
    batch = BatchGit(args.root, original_git)
    try:
        namespace["git"] = batch
        if args.session_deadline:
            registry = policy["Registry"](args.root, args.expected_policy, datetime.now(timezone.utc),
                                          repository=args.repository)
            registry.validate_publication(base=args.base or None)
            print(json.dumps(session_receipt(registry, policy)))
            return 0
        if args.timestamp == "-":
            options = ["--repo", str(args.root), "--repository", args.repository]
            if args.base:
                options += ["--base", args.base]
            if args.write_build:
                options.append("--write-build")
            return policy["main"](options)
        if args.write_build:
            raise ValueError("historical validation cannot write a publication bundle")
        as_of = datetime.fromtimestamp(int(args.timestamp), timezone.utc)
        registry = policy["Registry"](args.root, args.expected_policy, as_of, repository=args.repository)
        registry.validate_publication(base=args.base or None)
        return 0
    finally:
        namespace["git"] = original_git
        batch.close()


if __name__ == "__main__":
    raise SystemExit(main())
