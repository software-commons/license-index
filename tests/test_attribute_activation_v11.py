"""Versioned alternative activation from the shared question catalog."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.licensing_framework import load_definitions
from tools.records import DataError


ROOT = Path(__file__).resolve().parents[1]


class AlternativeActivationTests(unittest.TestCase):
    def test_either_distribution_route_activates_copy_duties(self):
        definitions = {row.id: row for row in load_definitions(
            ROOT / "licensing/attributes/v1.json")}
        self.assertEqual(len(definitions), 33)
        for identifier in ("provide_license_text_with_copies",
                           "pass_on_original_offer_notice"):
            duty = definitions[identifier]
            self.assertFalse(duty.applies({"redistribute_source": "prohibit",
                                           "redistribute_binary": "prohibit"}))
            self.assertTrue(duty.applies({"redistribute_source": "permit",
                                          "redistribute_binary": "prohibit"}))
            self.assertTrue(duty.applies({"redistribute_source": "prohibit",
                                          "redistribute_binary": "conditional"}))

    def test_unreachable_alternative_parent_is_rejected(self):
        rows = [
            {"id": "parent", "category": "example", "question": "Parent?",
             "complexity": 1, "options": ["permit", "no_preference"]},
            {"id": "child", "category": "example", "question": "Child?",
             "complexity": 1, "options": ["require", "no_preference"],
             "activate_any": {"parent": ["require"]}},
        ]
        with self.assertRaisesRegex(DataError, "unreachable licensing question activation"):
            load_definitions(json.dumps({"version": "1.1.0",
                                         "attributes": rows}).encode())

    def test_old_version_and_cycles_are_rejected(self):
        rows = [
            {"id": "a", "category": "example", "question": "A?", "complexity": 1,
             "options": ["permit", "no_preference"],
             "activate_any": {"b": ["permit"]}},
            {"id": "b", "category": "example", "question": "B?", "complexity": 1,
             "options": ["permit", "no_preference"],
             "activate_any": {"a": ["permit"]}},
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "attributes.json"
            path.write_text(json.dumps({"version": "1.0.0", "attributes": rows}))
            with self.assertRaisesRegex(DataError, "requires question framework 1.1.0"):
                load_definitions(path)
            path.write_text(json.dumps({"version": "1.1.0", "attributes": rows}))
            with self.assertRaisesRegex(DataError, "cyclic licensing question activation"):
                load_definitions(path)


if __name__ == "__main__":
    unittest.main()
