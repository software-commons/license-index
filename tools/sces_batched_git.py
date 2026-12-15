"""Run the pinned SCES policy with one Git blob transport per validation.

The policy's own Registry and checks execute unchanged. Only its repeated
Git show COMMIT:path reads of regular blobs use Git's batch protocol.
"""

from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
import re
import runpy
import subprocess


_EXACT_BLOB = re.compile(r"[0-9a-f]{40}:[^\r\n\x00]+\Z")


class BatchGit:
    def __init__(self, root, original):
        self.root = Path(root).resolve()
        self.original = original
        self.process = None

    def __call__(self, root, *args):
        if (Path(root).resolve() != self.root or len(args) != 2
                or args[0] != "show" or not _EXACT_BLOB.fullmatch(args[1])):
            return self.original(root, *args)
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
            return self.original(self.root, "show", expression)
        if (len(fields) != 3 or fields[1] != b"blob" or not fields[2].isdigit()
                or not re.fullmatch(rb"[0-9a-f]{40}", fields[0])):
            raise RuntimeError(f"invalid Git batch response for {expression!r}")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("repository")
    parser.add_argument("expected_policy")
    parser.add_argument("base")
    parser.add_argument("timestamp", help="historical Unix seconds, or - for current UTC")
    parser.add_argument("--write-build", action="store_true", help="ask the pinned policy to write a qualified publication bundle")
    args = parser.parse_args(argv)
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
