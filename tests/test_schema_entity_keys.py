"""Public entity schema must agree with kind-specific domain validation."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

try:
    from jsonschema import Draft202012Validator
except ImportError:  # Platform tests run without optional schema-validation dependencies.
    Draft202012Validator = None


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(Draft202012Validator is None, "jsonschema is not installed")
class RegistryUniquenessTests(unittest.TestCase):
    def test_catalog_cannot_replace_validator_schemas(self):
        from types import SimpleNamespace
        from tools import schema_check
        catalog = SimpleNamespace(root=Path("untrusted"))
        reads = []

        def read(path):
            if "schemas" not in path.parts:
                raise StopIteration
            reads.append(path)
            return {}

        with patch.object(schema_check, "read", side_effect=read), self.assertRaises(StopIteration):
            schema_check.main([], catalog=catalog)
        expected = set(schema_check._GENERATED_SCHEMAS.values()) | {"registry-v1.schema.json"}
        self.assertEqual(set(reads), {ROOT / "schemas/domain" / name for name in expected})

    def test_all_fields_and_json_comparison_semantics(self):
        from tools.schema_check import _RegistryValidator

        ref = {"kind": "claim", "id": "one", "revision": 1}
        summary = {"record": ref, "phase": "research", "execution": "job",
                   "result": "supported", "record_sha256": "a" * 64}
        schema = {"uniqueItems": True}
        original = Draft202012Validator(schema)
        fast = _RegistryValidator(schema)
        for row in (ref, summary):
            variations = [dict(row, **{k: "other" if type(v) is str else 2})
                          for k, v in row.items() if k != "record"]
            if row is summary:
                variations.extend(dict(row, record=dict(ref, **{k: v}))
                                  for k, v in (("id", "two"), ("kind", "source"), ("revision", 2)))
            self.assertTrue(fast.is_valid([row, *variations]))
            for other in [*variations, dict(reversed(list(row.items()))), dict(row, extra=True),
                          dict(row, revision=True), dict(row, revision=1.0), {},
                          {"record": ref}, [ref], False, None, "different"]:
                values = [row, other]
                with self.subTest(values=values):
                    self.assertEqual(fast.is_valid(values), original.is_valid(values))
            self.assertFalse(fast.is_valid([row, *variations, dict(row)]))
            self.assertTrue(_RegistryValidator({"uniqueItems": False}).is_valid([row, row]))

    def test_summary_numeric_identity_and_duplicates_after_fallback(self):
        from tools.schema_check import _RegistryValidator

        def summary(revision):
            return {"record": {"kind": "claim", "id": "one", "revision": revision},
                    "phase": "research", "execution": "run", "result": "supported",
                    "record_sha256": "a" * 64}

        schema = {"uniqueItems": True}
        for factory in (Draft202012Validator, _RegistryValidator):
            validator = factory(schema)
            self.assertTrue(validator.is_valid([summary(1), summary(True)]))
            self.assertFalse(validator.is_valid([summary(1), summary(1.0)]))
            self.assertFalse(validator.is_valid([summary(1), None, summary(2), summary(2)]))
            self.assertFalse(validator.is_valid([summary(1), "other", summary(1)]))

    def test_nested_refs_keep_item_validation_and_duplicate_diagnostics(self):
        from tools.schema_check import _RegistryValidator

        schema = {"$defs": {"refs": {"type": "array", "uniqueItems": True,
                                    "items": {"properties": {"revision": {"minimum": 1}}}}},
                  "properties": {"claims": {"$ref": "#/$defs/refs"}}}
        ref = {"kind": "claim", "id": "first", "revision": 1}
        data = {"claims": [ref, dict(ref, revision=0), dict(ref)]}
        errors = list(_RegistryValidator(schema).iter_errors(data))
        self.assertEqual({(tuple(e.path), e.validator) for e in errors},
                         {(("claims",), "uniqueItems"), (("claims", 1, "revision"), "minimum")})


class EntityKeySchemaTests(unittest.TestCase):
    @unittest.skipIf(Draft202012Validator is None, "jsonschema is not installed")
    def test_generation_schema_check_uses_exact_captured_catalog_bytes(self):
        from tools import licensing_framework as framework
        from tools.schema_check import _generation_package_from_frozen_catalog

        names = ("licensing/attributes/v1.json",
                 "licensing/attribute-bindings/v1.json", "licensing/clauses/v1.json")
        frozen = {name: (ROOT / name).read_bytes() for name in names}
        bindings = json.loads(frozen[names[1]])
        bindings["bindings"] = []
        frozen[names[1]] = (json.dumps(bindings, sort_keys=True,
                                      separators=(",", ":")) + "\n").encode()
        revision = json.loads(frozen[names[2]])["knowledge_revision"]
        report = {"release": revision, "source_commit": "a" * 40}
        exported = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            **report}, "entities": [], "claims": []}
        original_definitions = framework.load_definitions
        original_bindings = framework.load_attribute_bindings
        original_prompts = framework.load_category_prompts
        seen = {"vocabulary": 0, "bindings": 0, "prompts": 0}

        def checked_definitions(source, *args, **kwargs):
            self.assertIs(source, frozen[names[0]])
            seen["vocabulary"] += 1
            return original_definitions(source, *args, **kwargs)

        def checked_bindings(source, *args, **kwargs):
            self.assertIs(source, frozen[names[1]])
            seen["bindings"] += 1
            return original_bindings(source, *args, **kwargs)

        def checked_prompts(source):
            self.assertIs(source, frozen[names[0]])
            seen["prompts"] += 1
            return original_prompts(source)

        with patch("tools.licensing_framework.load_definitions",
                   side_effect=checked_definitions),                 patch("tools.licensing_framework.load_attribute_bindings",
                      side_effect=checked_bindings),                 patch("tools.licensing_framework.load_category_prompts",
                      side_effect=checked_prompts):
            package = _generation_package_from_frozen_catalog(
                exported, report, [], frozen)
        self.assertEqual(seen, {"vocabulary": 2, "bindings": 1, "prompts": 1})
        self.assertEqual(package["provenance.json"]["knowledge_revision"], revision)
        self.assertEqual(package["provenance.json"]["question_vocabulary_qualification"],
                         "frozen-source-unselected")
        from tools.schema_check import validate_generated_package
        validate_generated_package(package, ROOT)

    @unittest.skipIf(Draft202012Validator is None, "jsonschema is not installed")
    def test_clause_and_profile_keys_are_kind_specific(self):
        schema = json.loads((ROOT / "schemas/domain/registry-v1.schema.json").read_text())
        validator = Draft202012Validator({"$defs": schema["$defs"],
                                          "$ref": "#/$defs/entity"})
        base = {
            "id": "123456789abc4def8abc123456789abc",
            "kind": "clause", "name": "Synthetic clause", "state": "active",
            "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1},
            "candidate_ids": [], "aliases": [], "crosswalks": [], "relations": [],
        }
        self.assertTrue(validator.is_valid({**base, "clause_key": "synthetic-clause"}))
        self.assertFalse(validator.is_valid({**base, "clause_key": "synthetic-clause",
                                             "profile_key": "wrong"}))
        self.assertTrue(validator.is_valid({**base, "kind": "composition-profile",
                                            "profile_key": "synthetic-profile"}))
        self.assertFalse(validator.is_valid({**base, "kind": "composition-profile",
                                             "profile_key": "synthetic-profile",
                                             "clause_key": "wrong"}))
        ordinary = {**base, "kind": "license", "candidate_ids": [base["id"]]}
        self.assertTrue(validator.is_valid(ordinary))
        self.assertFalse(validator.is_valid({**ordinary, "clause_key": "wrong"}))
        self.assertFalse(validator.is_valid({**ordinary, "profile_key": "wrong"}))


if __name__ == "__main__":
    unittest.main()
