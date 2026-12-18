"""Check an exact public GitHub test merge against the active SCES selection.

This diagnostic has no issuer credentials, policy overrides or publication path.
"""

import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .preflight_review_stream import open_capture
from .records import require
from .review_snapshot import (
    GitHub, _REMOTE_URL, _git, capture_candidate_tree, capture_control_paths,
)


def _extend_history(root, snapshot):
    # The normal shallow checkout contains the merge and parents. Fetch only
    # the same ref, with a finite horizon. open_capture checks actual ancestry.
    _git(root, "fetch", "--quiet", "--depth=16", "--no-tags", "--no-recurse-submodules",
         "--no-auto-maintenance", "--", _REMOTE_URL, f"refs/pull/{snapshot.number}/merge",
         config=("http.followRedirects=false", "fetch.fsckObjects=true",
                 "protocol.allow=never", "protocol.https.allow=always"))
    fetched = _git(root, "rev-parse", "--verify", "FETCH_HEAD^{commit}").strip()
    require(fetched == snapshot.merge.encode("ascii"), "GitHub test merge moved during history capture")


@contextmanager
def open_pull_capture(github, snapshot, root, expected_merge):
    """Bind private mappings to the live test merge, never a caller-provided local tree."""
    require(snapshot.merge == expected_merge, "unexpected GitHub test merge")
    tree = capture_candidate_tree(snapshot, root)
    controls = capture_control_paths(root, snapshot)
    _extend_history(root, snapshot)
    with open_capture(root, snapshot.base, snapshot.merge, check_selection=True) as (receipt, files, diff):
        require(diff.transfer() == receipt["streams"]["patch"]["sha256"], "captured patch changed")
        require(github.get_pull(snapshot.number) == snapshot, "pull request changed during inspection")
        yield {**receipt, "snapshot": asdict(snapshot), "tree": tree, "protected_paths": controls,
               "scope": "public test merge inspection only"}, files, diff


def inspect_pull(github, number, expected_merge):
    snapshot = github.get_pull(number)
    with TemporaryDirectory() as directory:
        with open_pull_capture(github, snapshot, Path(directory), expected_merge) as (receipt, _, _patch):
            return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pull", required=True, type=int)
    parser.add_argument("--expected-merge", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect_pull(GitHub(), args.pull, args.expected_merge), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
