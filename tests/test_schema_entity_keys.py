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
