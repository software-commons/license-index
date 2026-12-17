"""Validate repository records and consumer output against the versioned JSON Schema."""

from argparse import ArgumentParser
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, RefResolver

from .distribution import (COVERAGE, SNAPSHOTS, discovery_export,
                           licensing_catalog_bytes, licensing_projection_artifacts, qualified_export, qualified_lookup)
from .qualification import qualified
from .records import Catalog, DataError, ROOT, decode, local_path, read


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


def validate_generated_package(package, root):
    """Check every versioned JSON member against its published domain schema."""
    for member, filename in _GENERATED_SCHEMAS.items():
        schema = read(root / "schemas/domain" / filename)
        _validate_local(schema, package[member])


def _generation_package_from_frozen_catalog(exported, report, claims, catalog_bytes):
    """Exercise generation against the same frozen bytes as the projection."""
    from .clause_library import ClauseLibrary
    from .clause_records import assemble_clause_catalog
    from .generation_engine import GenerationSession
    from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                      load_category_prompts, load_definitions)

    vocabulary = catalog_bytes["licensing/attributes/v1.json"]
    binding_bytes = catalog_bytes["licensing/attribute-bindings/v1.json"]
    snapshot = KnowledgeSnapshot._from_pinned_export(
        exported, load_definitions(vocabulary),
        bindings=load_attribute_bindings(
            binding_bytes,
            decode(catalog_bytes["licensing/clauses/v1.json"])["knowledge_revision"],
            selected_claims=claims),
        bindings_reviewed=True,
        catalog_revision=decode(binding_bytes)["knowledge_revision"],
        question_vocabulary_qualification="frozen-source-unselected")
    library = ClauseLibrary(assemble_clause_catalog(
        catalog_bytes["licensing/clauses/v1.json"],
        {name: payload for name, payload in catalog_bytes.items()
         if name.startswith("licensing/clauses/")
         and name != "licensing/clauses/v1.json"}),
        selected_claims=claims, eligible_entities=exported["entities"])
    return GenerationSession(
        snapshot, library, category_prompts=load_category_prompts(vocabulary)).package()


def main(argv=None, *, checked=None, catalog=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, help="pinned SCES policy checkout for active qualification")
    parser.add_argument("--base", help="full trusted Git SHA for the SCES history check")
    args = parser.parse_args(argv)

    root = catalog.root if catalog is not None else ROOT
    for filename in _GENERATED_SCHEMAS.values():
        Draft202012Validator.check_schema(read(root / "schemas/domain" / filename))
    schema = read(root / "schemas/domain/registry-v1.schema.json")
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
                output_schema = read(root / "schemas/domain" / schema_name)
                _validate_local(output_schema, decode(artifacts[name]))
            package = _generation_package_from_frozen_catalog(
                exported, report, claims, catalog_bytes)
            validate_generated_package(package, root)

    for name, rows in groups.items():
        entry_schema = {**schema, "$ref": f"#/$defs/{name}"}
        validator = Draft202012Validator(
            entry_schema,
            resolver=_LocalResolver.from_schema(entry_schema, store=local_schemas),
            format_checker=FormatChecker(),
        )
        for row in rows:
            validator.validate(row)


if __name__ == "__main__":
    main()
