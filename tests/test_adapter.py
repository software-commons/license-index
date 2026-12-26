"""The domain adapter and policy must work without any application package."""

import ast
from pathlib import Path
import unittest

from tools import clause_library, licensing_framework
from tools.assessment import Assessment
from tools.atomic_file import InstallError
from tools.composition import Composition
from tools.criteria import SelectionAnswer, evaluate_answer, express_grant
from tools.draft_comparison import draft_search_gaps, draft_wording_locations
from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot, load_definitions
from tools.terms import parse_expression, render
from tools.vocabulary import POLICY, comparison_prompts, related_contexts


ROOT = Path(__file__).resolve().parents[1]


def fixture():
    parent = AttributeDefinition("base", "test", "Base?", 1,
                                 ("conditional", "no_preference"), direction="grant")
    detail = AttributeDefinition("detail", "test", "Detail?", 1,
                                 ("permit", "prohibit", "no_preference"),
                                 activate_when={"base": ("permit",)})
    return KnowledgeSnapshot.from_fixture((parent, detail), [
        {"id": "one", "name": "One", "facts": {"detail": "permit"}},
        {"id": "two", "name": "Two", "facts": {"detail": "prohibit"}},
    ])


class AdapterTests(unittest.TestCase):
    def test_clauses_and_findings_share_immutable_inputs_and_detached_exports(self):
        self.assertIs(clause_library._freeze, licensing_framework._freeze)
        self.assertIs(clause_library._plain, licensing_framework._plain)
        record = {"authority": [{"claim": "a", "revision": 1, "limits": ["first", None, False]}]}
        frozen = clause_library._freeze(record)
        record["authority"][0]["claim"] = "changed"
        with self.assertRaises(TypeError):
            frozen["authority"][0]["limits"][0] = "changed"
        exported = licensing_framework._plain(frozen)
        exported["authority"][0]["limits"].append("changed")
        self.assertEqual(clause_library._plain(frozen), {
            "authority": [{"claim": "a", "revision": 1, "limits": ["first", None, False]}]})

    def test_domain_package_does_not_import_the_application(self):
        for file in (ROOT / "tools").glob("*.py"):
            tree = ast.parse(file.read_bytes())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotEqual((node.module or "").split(".")[0], "license_tools", file.name)
                if isinstance(node, ast.Import):
                    self.assertFalse(any(a.name.split(".")[0] == "license_tools" for a in node.names),
                                     file.name)

    def test_decision_paths_and_direct_assessment(self):
        snapshot = fixture()
        assessment = Assessment(snapshot)
        self.assertEqual(assessment.prioritize({"detail": 8}.get, None), ("base", 4))
        assessment.answers["base"] = SelectionAnswer("base", "conditional", direction="grant")
        self.assertEqual(assessment.prioritize({"detail": 8}.get, None), ("detail", 8))
        answer = SelectionAnswer("detail", "permit", "mandatory", direction="grant")
        assessment.answers["detail"] = answer
        self.assertEqual(assessment.remaining_ids(), {"one"})
        self.assertEqual(evaluate_answer(snapshot.candidates[1], answer)["outcome"], "conflict")
        self.assertEqual(assessment.compare_profiles("one", "two")["knowledge_qualification"], "synthetic")
        assessment.answers["base"] = SelectionAnswer("base", "no_preference")
        self.assertEqual(assessment.answer_records()["inactive_answers"], [answer.to_dict()])
        self.assertIsNone(assessment.prioritize({"detail": 8}.get, None))
        self.assertEqual(assessment.remaining_ids(), {"one", "two"})

    def test_fallback_filters_retain_missing_and_manual_review(self):
        result = draft_search_gaps(fixture(), [
            {"attribute": "detail", "decision": "permit", "parameters": {}},
            {"attribute": "base", "decision": "conditional", "parameters": {"condition": "xyz"}},
        ])
        self.assertEqual(result["manual_review"], ["base"])
        self.assertEqual(result["inspection_subsets"],
                         [{"attributes": ["detail"], "editions": 1, "outside_subset": ["base"]}])
        self.assertEqual(result["label_counts"]["detail"]["other_label"], 1)

    def test_declared_contradictions_require_all_chosen_terms(self):
        self.assertEqual(len(POLICY["contradictions"]), 9)
        for rule in POLICY["contradictions"]:
            selected = {t["attribute"]: t["states"][0] for t in rule["terms"]}
            with self.subTest(rule=rule["id"]):
                conflicts = Composition.intent_conflicts(selected)
                self.assertEqual([row["id"] for row in conflicts], [rule["id"]])
                self.assertEqual(conflicts[0]["qualification"], "structural-logic")
                for key in selected:
                    self.assertFalse(Composition.intent_conflicts({**selected, key: "no_preference"}))

    def test_scope_warnings_are_distinct_from_contradictions(self):
        self.assertEqual(len(POLICY["scopeReviews"]), 18)
        for rule in POLICY["scopeReviews"]:
            target = rule["target"]
            minimum = rule["minimum"]
            for n in range(len(rule["restrictions"]) + 1):
                decisions = dict.fromkeys(rule["restrictions"][:n], "prohibit")
                decisions[target] = rule["states"][0]
                rows = {r["id"]: r for r in Composition._scope_reviews(decisions)}
                with self.subTest(rule=rule["id"], n=n):
                    key = "scope-review-" + rule["id"]
                    self.assertEqual(key in rows, n >= minimum)
                    if n >= minimum:
                        self.assertEqual(rows[key]["qualification"], "procedural-uncertainty")
                        self.assertEqual(rows[key]["question_ids"], [*rule["restrictions"][:n], target])

    def test_policy_topics_refer_to_the_checked_vocabulary(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        keys = {d.id for d in definitions}
        for group in ("expressGrants", "expressDuties", "protectionTopics",
                      "conditionalReviews", "wordingSearch"):
            self.assertLessEqual(set(POLICY[group]), keys, group)
        for rule in POLICY["contradictions"]:
            self.assertLessEqual({t["attribute"] for t in rule["terms"]}, keys)
        for rule in POLICY["scopeReviews"]:
            self.assertLessEqual({rule["target"], *rule["restrictions"]}, keys)
        self.assertLessEqual(set(related_contexts()), keys)
        prompts = comparison_prompts("priority_topics")
        self.assertLessEqual(keys, set(prompts) | set(comparison_prompts("comparison_topics")))
        prompts.clear()
        self.assertEqual(len(comparison_prompts("priority_topics")), 27)
        self.assertTrue(express_grant("patent_grant", "permit"))
        self.assertFalse(express_grant("patent_grant", "no_preference"))

    def test_literals_require_boundaries_and_omit_user_content(self):
        text = "patented tool\nPatents\ntrade-mark\ntrade marks"
        unit = {"id": "unit", "version": 1, "license_utf8_range": {"start": 20},
                "rendered_text": text}
        for key, expected in (("patent_grant", ["Patents"]), ("trademark_use", ["trade-mark", "trade marks"])):
            rows = draft_wording_locations([unit], {"unit": {"variables": []}}, key)
            self.assertEqual([row["text"] for row in rows], expected)
            self.assertFalse(draft_wording_locations([unit], {"unit": {"variables": ["USER"]}}, key))
            for row in rows:
                self.assertEqual(text.encode()[row["start"] - 20:row["end"] - 20], row["text"].encode())

    def test_parsing_and_notice_rendering_do_not_write_or_select(self):
        expression = parse_expression("A OR B", {"A", "B"}, set())
        self.assertIsNone(expression["single_license_id"])
        self.assertEqual(expression["license_ids"], ["A", "B"])
        source = b"Copyright (c) <year> <copyright holders>\r\nremainder\r\n"
        self.assertEqual(render(source, "mit-notice", holder="Example", year="2030"),
                         b"Copyright (c) 2030 Example\r\nremainder\r\n")
        with self.assertRaises(InstallError):
            render(source * 2, "mit-notice", holder="Example", year="2030")
