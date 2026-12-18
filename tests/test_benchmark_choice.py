"""Scripted comparisons use synthetic candidates only."""
from unittest import TestCase

from tools.benchmark_choice import measure
from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot
from tools.records import DataError


class ChoiceBenchmarkTests(TestCase):
    def setUp(self):
        definition = AttributeDefinition("share", "sample", "Share copies?", 1,
                                         ("permit", "prohibit", "no_preference"))
        self.snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"share": {
                "state": state, "applicability": {"activity": key, "material": "software"}}}}
            for key, state in (("copy", "permit"), ("publish", "prohibit"))
        ])

    def test_distinct_targets_and_explicit_complete_scopes(self):
        output = measure(self.snapshot, ["copy", "publish"])
        self.assertEqual(output["qualification"], "synthetic")
        self.assertEqual(output["metrics"]["fixed"], {"total": 6, "median": 3, "worst": 3})
        self.assertEqual(output["metrics"]["adaptive"], output["metrics"]["fixed"])
        self.assertEqual(output["metrics"]["combined"], {"total": 4, "median": 2, "worst": 2})
        for row in output["runs"]:
            self.assertEqual(row["combined"]["remaining"], 2)
            self.assertTrue(row["combined"]["trace"][-1]["combined_scope"])

    def test_unknown_empty_and_repeated_ids_do_not_change_the_denominator(self):
        for ids in ([], ["copy", "copy"], ["absent"]):
            with self.assertRaises(DataError):
                measure(self.snapshot, ids)
