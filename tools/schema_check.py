"""Validate repository records and consumer output against the versioned JSON Schema."""

from argparse import ArgumentParser
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, RefResolver, ValidationError
from jsonschema.validators import extend

from .distribution import (COVERAGE, SNAPSHOTS, _generation_package_from_frozen_catalog,
                           discovery_export,
                           licensing_catalog_bytes, licensing_projection_artifacts, qualified_export, qualified_lookup)
from .qualification import qualified
from .records import Catalog, DataError, ROOT, SCHEMA_ROOT, decode, local_path, read


def _reference_identity(row):
    if (type(row) is dict and row.keys() == {"kind", "id", "revision"}
            and type(row["kind"]) is str and type(row["id"]) is str and type(row["revision"]) is int):
        return row["kind"], row["id"], row["revision"]


def _summary_identity(row):
    fields = ("phase", "execution", "result", "record_sha256")
    if (type(row) is dict and row.keys() == {"record", *fields}
            and all(type(row[k]) is str for k in fields)):
        record = _reference_identity(row["record"])
        if record is not None:
            return record, *(row[k] for k in fields)


def _unique_records(validator, enabled, instance, schema):
    # Exact tuples include all JSON fields. Never coerce numeric types or
    # discard extra fields. All other shapes keep the standard comparison.
    if enabled and type(instance) is list and len(instance) > 1:
        identity = _reference_identity if _reference_identity(instance[0]) is not None else _summary_identity
        seen = set()
        for row in instance:
            key = identity(row)
            if key is None:
                break
            if key in seen:
                yield ValidationError("duplicate registry reference or verification summary")
                return
            seen.add(key)
        else:
            return
    yield from Draft202012Validator.VALIDATORS["uniqueItems"](validator, enabled, instance, schema)


_RegistryValidator = extend(Draft202012Validator, {"uniqueItems": _unique_records})


class _LocalResolver(RefResolver):
    def resolve_remote(self, uri):
        raise DataError(f"schema reference is not in the local policy bundle: {uri}")


_GENERATED_SCHEMAS = {
    "license.json": "generated-license-spec-v1.schema.json",
    "provenance.json": "generated-license-provenance-v1.schema.json",
    "review.json": "generated-license-review-v1.schema.json",
}


def _validate_local(schema, instance):
    """Validate a domain result without resolving a reference over the network."""
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(
        schema, resolver=_LocalResolver.from_schema(schema, store={}),
        format_checker=FormatChecker(),
    ).validate(instance)


def validate_generated_package(package, root=None):
    """Check every versioned JSON member against its published domain schema."""
    for member, filename in _GENERATED_SCHEMAS.items():
        schema = read(SCHEMA_ROOT / "schemas/domain" / filename)
        _validate_local(schema, package[member])
    from .generated_schema import validate_package_consistency
    validate_package_consistency(package)


def main(argv=None, *, checked=None, catalog=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, help="pinned SCES policy checkout for active qualification")
    parser.add_argument("--base", help="full trusted Git SHA for the SCES history check")
    args = parser.parse_args(argv)

    root = catalog.root if catalog is not None else ROOT
    for filename in _GENERATED_SCHEMAS.values():
        Draft202012Validator.check_schema(read(SCHEMA_ROOT / "schemas/domain" / filename))
    schema = read(SCHEMA_ROOT / "schemas/domain/registry-v1.schema.json")
    Draft202012Validator.check_schema(schema)
    catalog = catalog if catalog is not None else Catalog(root)
    snapshots = [read(root / COVERAGE), *(read(path) for path in sorted((root / SNAPSHOTS).rglob("*.json")))]
    groups = {
        "candidate": catalog.candidates.values(),
        "entity": catalog.entities.values(),
        "coverage": snapshots,
        "source": (read(local_path(root, name)) for name in sorted({row["source_manifest"] for row in snapshots})),
        "export": (discovery_export(catalog),),
    }
    local_schemas = {}
    selection = root / "sces/publication.json"
    if selection.exists() or selection.is_symlink():
        if args.policy is None:
            parser.error("an active publication requires --policy with the pinned SCES bundle")
        # The standard-library CLI can project qualified data without loading the schema checker.
        from .stage_release import policy_schema

        report, claims = checked if checked is not None else qualified(catalog, args.policy, base=args.base)
        contracts = decode(policy_schema(args.policy))
        local_schemas[contracts["$id"]] = contracts
        exported = qualified_export(catalog, report, claims)
        entities = exported["entities"]
        groups["qualified_export"] = (exported,)
        lookup_id = next((relation["target"]["id"] for entity in entities for relation in entity["relations"]
                          if "index" not in relation["target"]), entities[0]["id"])
        groups["qualified_lookup"] = (qualified_lookup(entities, lookup_id),)
        catalog_bytes = licensing_catalog_bytes(catalog, report)
        if catalog_bytes is not None:
            artifacts = licensing_projection_artifacts(
                catalog, report, claims, catalog_bytes=catalog_bytes)
            for name, schema_name in (
                    ("licensing/qualified-snapshot-v1.json", "licensing-snapshot-v1.schema.json"),
                    ("licensing/qualified-snapshot-manifest-v1.json",
                     "licensing-snapshot-manifest-v1.schema.json")):
                output_schema = read(SCHEMA_ROOT / "schemas/domain" / schema_name)
                _validate_local(output_schema, decode(artifacts[name]))
            package = _generation_package_from_frozen_catalog(
                exported, report, claims, catalog_bytes)
            validate_generated_package(package)

    for name, rows in groups.items():
        entry_schema = {**schema, "$ref": f"#/$defs/{name}"}
        validator = _RegistryValidator(
            entry_schema,
            resolver=_LocalResolver.from_schema(entry_schema, store=local_schemas),
            format_checker=FormatChecker(),
        )
        for row in rows:
            validator.validate(row)


if __name__ == "__main__":
    main()
