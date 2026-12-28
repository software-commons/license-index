"""Build, verify and query the License Index as a knowledge product."""

from __future__ import annotations

import argparse
from functools import partial
import json
from pathlib import Path
import sys

from commons_engine import DataError as InterpretationError

from .atomic_file import InstallError
from .clause_library import ClauseError
from .records import Catalog, DataError, ROOT, VERSION, encode, require


OPERATIONS = {
    "show": "inspect one discovered or qualified record",
    "coverage": "show population, text, research and qualification counts",
    "validate": "validate repository data and history",
    "export": "write an offline JSON discovery view or qualified payload to stdout",
    "bundle": "write a deterministic offline development ZIP",
    "knowledge": "build the standalone machine-actionable dataset from selected inputs",
    "review-plan": "plan evidence review for provisional facets or catalog admission",
}


def configure(sub, command):
    if command == "knowledge":
        sub.add_argument("--policy", type=Path, required=True, help="checkout at the pinned SCES commit")
        sub.add_argument("output", type=Path, help="new data-only ZIP outside the index")
        sub.add_argument("--also-development", type=Path, help="write a development ZIP from the same checked inputs")
    if command == "show":
        sub.add_argument("identifier")
    if command in {"validate", "export", "coverage", "show", "bundle"}:
        sub.add_argument("--policy", type=Path, help="checkout at the pinned SCES commit")
    if command == "validate":
        sub.add_argument("--base", help="full SHA of a trusted prior commit")
        archive = sub.add_mutually_exclusive_group()
        archive.add_argument("--spdx-archive", type=Path, help="replay the pinned SPDX archive from a local file")
        archive.add_argument("--fetch-spdx-archive", action="store_true",
                             help="retrieve and replay the pinned SPDX archive")
        sub.add_argument("--parallel-sces", action="store_true",
                         help="overlap current and historical SCES validation with --base, --policy and a local or fetched SPDX archive")
        sub.add_argument("--schema", action="store_true",
                         help="also check domain JSON Schema using this run's qualified result")
        rights = sub.add_mutually_exclusive_group()
        rights.add_argument("--rights-root", type=Path, help="verify publisher rights bytes from a local directory")
        rights.add_argument("--fetch-rights", action="store_true", help="verify pinned publisher rights over HTTPS")
    if command in {"export", "show"}:
        sub.add_argument("--qualified", action="store_true", help="require a current SCES-qualified selection")
    if command == "bundle":
        sub.add_argument("output", type=Path)
    if command == "review-plan":
        sub.add_argument("identifiers", nargs="*", metavar="ID", help="omit to plan the entire selected population")
        sub.add_argument("--admission", action="store_true", help="plan canonical admission from discovery records")


def parser(prog="license-index"):
    cli = argparse.ArgumentParser(prog=prog, description=__doc__)
    cli.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    cli.add_argument("--json", action="store_true", help="return structured JSON")
    cli.add_argument("--root", type=Path, default=ROOT, required=prog == "license-data",
                     help="root of the License Index checkout or development archive")
    commands = cli.add_subparsers(dest="command", required=True)
    for command, help_text in OPERATIONS.items():
        sub = commands.add_parser(command, help=help_text, description=help_text)
        sub.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        configure(sub, command)
    return cli


def validate_product(engine, payload, args):
    """Validate the common package and run the complete archive checks exactly once."""
    from .product import _materialize
    require(args.command == "validate" and args.policy is None,
            "expected offline validation without a live policy")
    # The common projection requires the archive manifest and scoped snapshot.
    # The regular validator replays discovery, archived claims and clause bindings,
    # including the caller's optional source, rights and schema checks.
    with _materialize(engine, payload) as (catalog, _):
        return execute(catalog, args)


def execute(catalog, args):
    command = args.command
    if command == "knowledge":
        from .product import build
        return build(catalog, args.output, policy=args.policy, development=args.also_development), None
    if command == "coverage":
        from .distribution import coverage_assessment, validate
        claims = validate(catalog, policy=args.policy)[1] if args.policy else ()
        return coverage_assessment(catalog, claims, policy=args.policy), None
    if command == "review-plan":
        from .review_plan import build_admission_plan, build_plan
        if args.admission:
            return build_admission_plan(catalog, args.identifiers), None
        return build_plan(catalog, args.identifiers), None
    if command in {"show", "export"} and args.qualified:
        from .distribution import qualified_export, qualified_lookup, validate
        require(command != "show" or args.policy is not None, "show --qualified requires --policy with the pinned SCES checkout")
        report, claims = validate(catalog, policy=args.policy)
        selection = qualified_export(catalog, report, claims)
        if command == "show":
            return qualified_lookup(selection["entities"], args.identifier), None
        return selection, None
    if command in {"validate", "export", "bundle"}:
        from .distribution import (
            bundle, coverage_assessment, discovery_export, read_rights_document, validate, validate_discovery,
        )
        if command == "bundle":
            return bundle(catalog, args.output, policy=args.policy), None
        if command == "export":
            if args.policy is None:
                validate_discovery(catalog)
            else:
                validate(catalog, policy=args.policy)
            return discovery_export(catalog), None
        if command == "validate":
            rights_reader = None
            if args.rights_root is not None or args.fetch_rights:
                rights_dir = args.rights_root.resolve() if args.rights_root is not None else None
                rights_reader = partial(read_rights_document, root=rights_dir)
            report, claims = validate(catalog, args.base, args.policy, spdx_archive=args.spdx_archive,
                                      fetch_spdx_archive=args.fetch_spdx_archive, rights_reader=rights_reader,
                                      parallel_sces=args.parallel_sces)
            if args.schema:
                try:
                    from .schema_check import main as schema_check
                except ModuleNotFoundError as error:
                    if error.name != "jsonschema":
                        raise
                    raise DataError("Install software-commons-license-index[schema] to use --schema") from error
                schema_args = []
                if args.policy is not None:
                    schema_args.extend(["--policy", str(args.policy)])
                if args.base is not None:
                    schema_args.extend(["--base", args.base])
                schema_check(schema_args, checked=(report, claims), catalog=catalog)
            rights_status = "verified" if rights_reader is not None else "references-only"
            spdx_status = "upstream" if args.fetch_spdx_archive else ("local-current" if args.spdx_archive else "references-only")
            message = f"Valid registry (SPDX replay: {spdx_status}, pinned publisher rights digests: {rights_status})"
            coverage = coverage_assessment(catalog, claims, base=args.base, policy=args.policy)
            return {"valid": True, "qualification": report, "coverage": coverage,
                    "spdx_replay": spdx_status, "pinned_publisher_rights_digests": rights_status}, message
    if command == "show":
        require(args.policy is None, "show --policy requires --qualified")
    row = catalog.resolve(args.identifier)
    item = catalog.describe(row)
    if command == "show":
        return item, None
    raise DataError(f"unknown index operation: {command}")


def main(argv=None, *, prog="license-index"):
    args = parser(prog).parse_args(argv)
    try:
        result, human = execute(Catalog(args.root), args)
        if args.json or human is None:
            sys.stdout.buffer.write(encode(result))
        elif isinstance(human, bytes):
            sys.stdout.buffer.write(human)
        elif human:
            sys.stdout.buffer.write((human + "\n").encode("utf-8"))
        return 0
    except (DataError, InterpretationError, InstallError, ClauseError, OSError, UnicodeError,
            KeyError, TypeError, json.JSONDecodeError, EOFError) as error:
        if args.json:
            sys.stderr.buffer.write(encode({"error": str(error)}))
        else:
            message = f"{prog}: {error}"
            sys.stderr.buffer.write((message + "\n").encode("utf-8"))
        return 1


def data_main():
    return main(prog="license-data")


if __name__ == "__main__":
    raise SystemExit(main())
