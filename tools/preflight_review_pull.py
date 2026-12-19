"""Check an exact GitHub test merge or merge group against the active SCES selection.

This diagnostic has no issuer credentials, policy overrides or publication path.
"""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .preflight_review_graph import frozen_source_id
from .preflight_review_stream import open_capture
from .records import require
from .review_queue import capture_queue_observation
from .review_snapshot import (
    GitHub, SnapshotError, _REMOTE_URL, _git, capture_candidate_tree, capture_control_paths,
)


def _extend_history(root, snapshot, *, queue_ref=None):
    # Engineering work may place the selection many commits behind the PR.
    # Never use a candidate-supplied object ID as the remote fetch target.
    source = frozen_source_id(root, snapshot.merge)
    ref = queue_ref or f"refs/pull/{snapshot.number}/merge"
    for depth in (16, 128, 256):
        _git(root, "fetch", "--quiet", f"--depth={depth}", "--no-tags", "--no-recurse-submodules",
             "--no-auto-maintenance", "--", _REMOTE_URL, ref,
             config=("http.followRedirects=false", "fetch.fsckObjects=true",
                     "protocol.allow=never", "protocol.https.allow=always"))
        fetched = _git(root, "rev-parse", "--verify", "FETCH_HEAD^{commit}").strip()
        require(fetched == snapshot.merge.encode("ascii"), "GitHub merge moved during history capture")
        try:
            _git(root, "merge-base", "--is-ancestor", source, snapshot.merge)
            return
        except SnapshotError:
            if depth == 256 or _git(root, "rev-parse", "--is-shallow-repository").strip() != b"true":
                raise


@contextmanager
def open_pull_capture(github, snapshot, root, expected_merge):
    """Bind private mappings to the live test merge, never a caller-provided local tree."""
    require(snapshot.merge == expected_merge, "unexpected GitHub test merge")
    with _open_merge_capture(github, snapshot, root) as captured:
        yield captured


@contextmanager
def _open_merge_capture(github, pull, root, *, observation=None):
    options = {}
    snapshot = pull
    if observation is not None:
        snapshot = replace(pull, merge=observation["merge"])
        options["queue_ref"] = observation["queue_ref"]
    tree = capture_candidate_tree(snapshot, root, **options)
    controls = capture_control_paths(root, snapshot)
    _extend_history(root, snapshot, **options)
    with open_capture(root, snapshot.base, snapshot.merge, check_selection=True) as (receipt, files, diff):
        require(diff.transfer() == receipt["streams"]["patch"]["sha256"], "captured patch changed")
        require(github.get_pull(pull.number) == pull, "pull request changed during inspection")
        result = {**receipt, "snapshot": asdict(snapshot), "tree": tree, "protected_paths": controls,
                  "scope": "public test merge inspection only"}
        if observation is not None:
            current = _queue_observation(github, pull, observation["observed_run_id"])
            require(current == observation, "queue identity or CI changed during inspection")
            result.update(scope="public merge group inspection only", pull=asdict(pull),
                          queue=observation)
        yield result, files, diff


def _queue_observation(github, pull, run_id):
    from .review_gate import ACTIONS_APP_ID
    return capture_queue_observation(github, pull, run_id, actions_app_id=ACTIONS_APP_ID)


def inspect_queue(github, number, expected_merge, run_id):
    """Inspect the observed queue ref only. Never fall back to the PR merge."""
    pull = github.get_pull(number)
    observation = _queue_observation(github, pull, run_id)
    require(observation["merge"] == expected_merge, "unexpected GitHub merge group")
    with TemporaryDirectory() as directory:
        with _open_merge_capture(github, pull, Path(directory), observation=observation) as captured:
            return captured[0]


def inspect_pull(github, number, expected_merge):
    snapshot = github.get_pull(number)
    with TemporaryDirectory() as directory:
        with open_pull_capture(github, snapshot, Path(directory), expected_merge) as (receipt, _, _patch):
            return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pull", required=True, type=int)
    parser.add_argument("--expected-merge", required=True)
    parser.add_argument("--queue-run", type=int,
                        help="inspect this successful merge_group Actions run and its queue commit")
    args = parser.parse_args()
    try:
        if args.queue_run is None:
            receipt = inspect_pull(GitHub(), args.pull, args.expected_merge)
        else:
            receipt = inspect_queue(GitHub(), args.pull, args.expected_merge, args.queue_run)
        print(json.dumps(receipt, sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
