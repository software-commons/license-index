"""Reproduce two release ZIPs after one complete SCES qualification pass."""

import argparse
from pathlib import Path
import sys

from .distribution import validate_build_destination
from .records import Catalog, DataError, ROOT, encode, require
from .li_install import InstallError, write_license
from .stage_release import stage_pair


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
        validate_build_destination(args.root, request)
        require(not args.second_request.exists() and not args.second_request.is_symlink(),
                "release request output already exists")
        write_license(args.second_request, b"", dry_run=True)
        first, second = stage_pair(
            Catalog(args.root), args.policy, args.first, args.second, args.base, schema=args.schema,
        )
        write_license(args.second_request, encode(second))
    except (DataError, InstallError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"stage reproduction: {error}\n")
    sys.stdout.buffer.write(encode(first))


if __name__ == "__main__":
    main()
