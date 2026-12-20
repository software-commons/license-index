"""Exercise the public registry schema and the domain check on identical records."""

import json
from pathlib import Path
import unittest

from tools.qualification import _validate_entities
from tools.records import DataError

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None


class EntityKeyAgreementTests(unittest.TestCase):
    @unittest.skipIf(Draft202012Validator is None, "jsonschema is not installed")
    def test_only_the_owning_kind_accepts_each_key(self):
        path = Path(__file__).resolve().parents[1] / "schemas/domain/registry-v1.schema.json"
        schema = json.loads(path.read_bytes())
        validator = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/entity"})
        identity = "123456789abc4def8abc123456789abc"
        owners = {"clause": "clause_key", "composition-profile": "profile_key"}
        for kind in ("license", "exception", "related-instrument", "family", *owners):
            for keys in ((), ("clause_key",), ("profile_key",), tuple(owners.values())):
                with self.subTest(kind=kind, keys=keys):
                    record = {
                        "id": identity, "name": "Synthetic record", "state": "active", "kind": kind,
                        "candidate_ids": [] if kind in owners else [identity],
                        "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1},
                        "aliases": [], "crosswalks": [], "relations": [],
                        **{key: "synthetic-key" for key in keys},
                    }
                    expected = keys == ((owners[kind],) if kind in owners else ())
                    if expected:
                        _validate_entities({identity: record})
                    else:
                        with self.assertRaises(DataError):
                            _validate_entities({identity: record})
                    self.assertEqual(validator.is_valid(record), expected)
                    if expected and kind in owners:
                        for ending in ("\n", "\r", "\r\n", "\u2028", "\u2029"):
                            with self.subTest(ending=ending):
                                invalid = {**record, owners[kind]: "synthetic-key" + ending}
                                with self.assertRaises(DataError):
                                    _validate_entities({identity: invalid})
                                self.assertFalse(validator.is_valid(invalid))
