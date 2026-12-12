"""CLI presentation tests with explicitly synthetic engine inputs."""

from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools.index import parser
from tools.licensing_cli import (_checked_offline_clause_provenance,
                                 choose_command, generate_command)
from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot, load_definitions
from tools.records import DataError


ROOT = Path(__file__).resolve().parent.parent
REVISION = json.loads((ROOT / "licensing/clauses/v1.json").read_text(encoding="utf-8"))["knowledge_revision"]


class LicensingCliTests(unittest.TestCase):
    def test_offline_clause_and_entity_bytes_are_bound_to_manifest(self):
        catalog = json.dumps({"clauses": [], "rules": [], "equivalences": []}).encode()
        entities = json.dumps([{"id": "accepted-clause", "kind": "clause"}]).encode()
        manifest = {"clauses_sha256": sha256(catalog).hexdigest(),
                    "qualified_entities_sha256": sha256(entities).hexdigest()}
        self.assertEqual(_checked_offline_clause_provenance(manifest, catalog, entities),
                         json.loads(entities))
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance(manifest, catalog + b" ", entities)
        with self.assertRaisesRegex(DataError, "entity integrity"):
            _checked_offline_clause_provenance(manifest, catalog, entities + b" ")
        self.assertEqual(_checked_offline_clause_provenance({}, catalog), [])
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance({}, b'{"clauses":[{}]}')

    def test_parser_exposes_both_engine_commands(self):
        self.assertEqual(parser().parse_args(["choose", "--json"]).command, "choose")
        self.assertEqual(parser().parse_args(["generate", "--json"]).command, "generate")

    def test_choose_replays_answers_and_reports_evidence_tiers(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        action = {"attribute_id": "use_software", "state": "permit", "strength": "mandatory"}
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    action, {"action": "revise", "attribute_id": "use_software",
                             "state": "permit"}]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["recommended"]["id"], "a")
        self.assertEqual(result["answers"][0]["strength"], "mandatory")
        self.assertIn("1 excluded", human)
        self.assertNotIn("No further question can distinguish", human)

    def test_choose_names_supported_leader_with_unresolved_alternative(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    {"attribute_id": "use_software", "state": "permit",
                     "strength": "mandatory"}]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["status"], "supported_with_uncertainty")
        self.assertIsNone(result["recommended"])
        self.assertIn("Evidence-supported leader among assessed candidates: Synthetic A", human)
        self.assertIn("Unresolved candidates may also satisfy", human)

    def test_choose_explains_when_selected_evidence_cannot_ask_more(self):
        snapshot = KnowledgeSnapshot.from_fixture((AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference")),), (
            {"id": "a", "name": "Synthetic A", "facts": {}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 2)
        self.assertIsNone(result["next_question"])
        self.assertIn("No further question can distinguish", human)

    def test_choose_can_revise_strength_after_last_question(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "permit", "y", "revise use_software permit preference", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["answers"][0]["strength"], "preference")
        self.assertEqual(result["candidate_count"], 2)

    def test_choose_accepts_exact_scoped_condition_package(self):
        definition = AttributeDefinition(
            id="commercial_use", category="synthetic",
            question="May people use it for business?", complexity=1,
            options=("conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"commercial_use": {
                "state": "conditional", "conditions": ["Accept notice", "Limit usage"],
                "applicability": {"edition": "edition-one"},
                "scope": {"activity": "business-use", "material": "covered-software"}}}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        displayed = []
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "conditional", "1", "y", "done"]), \
                patch("tools.licensing_cli._print_line", side_effect=displayed.append):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["answers"][0]["conditions"], ["Accept notice", "Limit usage"])
        self.assertEqual(result["answers"][0]["context"], {
            "edition": "edition-one", "activity": "business-use",
            "material": "covered-software"})
        self.assertEqual(result["best_supported"][0]["evaluations"]["commercial_use"]["outcome"],
                         "supported")
        self.assertTrue(any("every condition" in line for line in displayed))

    def test_choose_revision_can_adopt_exact_condition_package(self):
        definition = AttributeDefinition(
            id="commercial_use", category="synthetic",
            question="May people use it for business?", complexity=1,
            options=("conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"commercial_use": {
                "state": "conditional", "conditions": ["Exact term"],
                "scope": {"activity": "business-use"}}}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "no_preference", "revise commercial_use conditional", "1", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["answers"][0]["conditions"], ["Exact term"])
        self.assertEqual(result["answers"][0]["context"]["activity"], "business-use")
        self.assertEqual(result["best_supported"][0]["evaluations"]["commercial_use"]["outcome"],
                         "supported")

    def test_choose_custom_condition_does_not_claim_exact_support(self):
        definition = AttributeDefinition(
            id="commercial_use", category="synthetic",
            question="May people use it for business?", complexity=1,
            options=("conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"commercial_use": {
                "state": "conditional", "conditions": ["Existing condition"],
                "scope": {"activity": "business-use"}}}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "conditional", "0", "My separate condition", "y", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["answers"][0]["conditions"], ["My separate condition"])
        self.assertEqual(result["best_supported"][0]["evaluations"]["commercial_use"]["outcome"],
                         "conditional")

    def test_generate_can_revise_after_skipping_last_category(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A"},
        ), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, {"claims": []})), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"synthetic": "Set use terms?"}), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "2", "revise category:synthetic specify", "permit", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        self.assertIn('"permit"', json.dumps(result["package"]["license.json"]))

    def test_generate_replays_choices_and_reports_unqualified_text(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, {"claims": []})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, human = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertIsNone(result["package"]["LICENSE"])
        self.assertTrue(any(row.get("attribute") == "use_software"
                            for row in result["package"]["review.json"]["unsupported_provisions"]))
        self.assertIn("Generation status: incomplete", human)

    def test_generate_replay_can_remove_an_answer(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
            {"action": "remove", "question_id": "use_software"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, {"claims": []})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertFalse(result["package"]["license.json"]["decisions"])
        self.assertEqual(result["next_question"]["id"], "use_software")


if __name__ == "__main__":
    unittest.main()
