"""Reproduce two release ZIPs after one complete SCES qualification pass."""

import argparse
from pathlib import Path
import sys

from .records import Catalog, DataError, ROOT, encode
from .li_install import InstallError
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
        first, second = stage_pair(
            Catalog(args.root), args.policy, args.first, args.second, args.base, schema=args.schema,
        )
        args.second_request.write_bytes(encode(second))
    except (DataError, InstallError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"stage reproduction: {error}\n")
    sys.stdout.buffer.write(encode(first))


if __name__ == "__main__":
    main()
