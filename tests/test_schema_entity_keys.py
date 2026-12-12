"""Public entity schema must agree with kind-specific domain validation."""

import json
from pathlib import Path
import unittest

try:
    from jsonschema import Draft202012Validator
except ImportError:  # Platform tests run without optional schema-validation dependencies.
    Draft202012Validator = None


ROOT = Path(__file__).resolve().parents[1]


class EntityKeySchemaTests(unittest.TestCase):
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
