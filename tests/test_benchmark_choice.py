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
        self.assertEqual(output["metrics"]["fixed_combined"], output["metrics"]["combined"])
        self.assertEqual(output["answer_prompts"]["fixed"]["total"], 8)
        self.assertEqual(output["answer_prompts"]["combined"]["total"], 6)
        for row in output["runs"]:
            self.assertEqual(row["combined"]["remaining"], 2)
            self.assertTrue(row["combined"]["trace"][-1]["combined_scope"])

    def test_condition_menu_can_supply_scope_but_still_requires_strength(self):
        definition = AttributeDefinition("share", "sample", "Share copies?", 1,
                                         ("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "copy", "name": "Copy", "facts": {"share": {
                "state": "permit", "conditions": ["retain notice"],
                "applicability": {"activity": "copy", "material": "software"}}}}
        ])
        row = measure(snapshot, ["copy"])["runs"][0]
        for mode in ("fixed_combined", "combined"):
            self.assertEqual(row[mode]["questions"], 1)
            self.assertEqual(row[mode]["answer_prompts"], 3)
            self.assertEqual(row[mode]["trace"][0]["followups"], ["conditions", "mandatory"])
            self.assertTrue(row[mode]["trace"][0]["combined_scope"])

    def test_fixed_order_revisits_newly_applicable_earlier_definition(self):
        options = ("permit", "prohibit", "no_preference")
        child = AttributeDefinition("child", "sample", "Modify?", 1, options,
                                    activate_when={"parent": ("permit",)})
        parent = AttributeDefinition("parent", "sample", "Use?", 1, options)
        snapshot = KnowledgeSnapshot.from_fixture((child, parent), [
            {"id": "copy", "name": "Copy", "facts": {"parent": {"state": "permit"}}}
        ])
        row = measure(snapshot, ["copy"])["runs"][0]
        for mode in ("fixed", "fixed_combined"):
            self.assertEqual([item["question"] for item in row[mode]["trace"]], ["parent", "child"])
            self.assertEqual(row[mode]["answer_prompts"], 3)

    def test_unknown_empty_and_repeated_ids_do_not_change_the_denominator(self):
        for ids in ([], ["copy", "copy"], ["absent"]):
            with self.assertRaises(DataError):
                measure(self.snapshot, ids)
