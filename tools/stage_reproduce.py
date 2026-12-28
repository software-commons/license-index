"""Reproduce two release ZIPs after one complete SCES qualification pass."""

import argparse
from pathlib import Path
import sys

from .records import Catalog, DataError, ROOT, encode, require
from .atomic_file import InstallError, write_license
from .stage_release import _check_request, _preflight_output, _recheck_staged_files, _stage_pair


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--root", default=ROOT, type=Path)
    parser.add_argument("--schema", action="store_true", help="check domain schema against the qualified result")
    parser.add_argument("--second-request", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        request = args.second_request.resolve()
        require(request not in {args.first.resolve(), args.second.resolve()},
                "release request must be separate from both ZIP replicas")
        _preflight_output(args.root, args.second_request)
        first, second, deadline, states = _stage_pair(
            Catalog(args.root), args.policy, args.first, args.second, args.base, schema=args.schema,
        )

        def verify_inputs(_):
            _check_request(args.policy, deadline)
            _recheck_staged_files(states)

        payload = encode(first)

        def finish():
            # Keep the new request under the writer's rollback guard until both
            # replicas pass the final checks and the other request is delivered.
            verify_inputs(None)
            require(sys.stdout.buffer.write(payload) == len(payload), "incomplete first release request")
            sys.stdout.buffer.flush()

        write_license(args.second_request, encode(second), before_publish=verify_inputs, after_publish=finish)
    except (DataError, InstallError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"stage reproduction: {error}\n")


if __name__ == "__main__":
    main()
