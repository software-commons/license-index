"""Synthetic projection scenarios using the exact unselected mapping candidates."""
import json
from pathlib import Path
import unittest
from argparse import Namespace
from types import SimpleNamespace
from unittest.mock import patch

from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot
from tools.licensing_cli import choose_command
from tools.records import Catalog, DataError
from tools.selection_engine import SelectionSession

ROOT = Path(__file__).resolve().parents[1]
ENTITY = "23a2bdf0d2b24757ab558f8dae837e0f"
OTHER = "aaaaaaaaaaaa4aaa8aaaaaaaaaaaaaaa"

def snapshot(attribute="redistribute_binary"):
    tail = "binary" if attribute == "redistribute_binary" else "source"
    stem = f"polyform-free-trial-1-0-0-redistribute-{tail}"
    premise = json.loads((ROOT / f"sces/records/claim/{stem}--1.json").read_bytes())
    mapping = json.loads((ROOT / f"sces/records/claim/{stem}-attribute-mapping--1.json").read_bytes())
    dependency = json.loads((ROOT / f"sces/records/dependency/{stem}-attribute-mapping-premise--1.json").read_bytes())
    binding = next(row for row in json.loads((ROOT / "sces/artifacts/attribute-mapping-v1/polyform-free-trial-distribution-bindings-candidate.json").read_bytes())["bindings"]
                   if row["attribute_id"] == attribute)
    definition = AttributeDefinition(attribute, "synthetic", "Share copies?", 1,
                                     ("permit", "prohibit", "conditional", "no_preference"))
    export = {"release": {"repository": "software-commons/license-index", "synthetic": False,
                          "outcome": "structure-and-recorded-review-qualified", "release": "synthetic-projection", "source_commit": "a" * 40},
              "entities": [{"id": ENTITY, "name": "Free Trial fixture", "kind": "license",
                            "state": "active", "identity_scope": Catalog(ROOT).entities[ENTITY]["identity_scope"], "crosswalks": []},
                           {"id": OTHER, "name": "Unknown fixture", "kind": "license",
                            "state": "active", "identity_scope": {}, "crosswalks": []}],
              "claims": [{"claim": premise, "dependencies": []},
                         {"claim": mapping, "dependencies": [dependency]}]}
    model = KnowledgeSnapshot.from_fixture_export(export, (definition,),
                                                     bindings=[binding], bindings_reviewed=True)
    return model, binding

def outcome(session, attribute):
    return next(row for row in session.inspect_candidates() if row["id"] == ENTITY)["evaluations"][attribute]["outcome"]

class ConditionedProhibitionTests(unittest.TestCase):
    def test_machine_replay_and_interactive_confirmation(self):
        model, binding = snapshot()
        confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                        "conditions": binding["conditions"], "confirmed": True}
        action = {"attribute_id": "redistribute_binary", "state": "permit",
                  "strength": "mandatory", "applicability_confirmation": confirmation}
        with patch("tools.licensing_cli.load_knowledge", return_value=(model, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[action]):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["answers"][0]["applicability_confirmation"], confirmation)
        with patch("tools.licensing_cli.load_knowledge", return_value=(model, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    action, {"action": "revise", "attribute_id": "redistribute_binary", "state": "permit"}]):
            revised, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(revised["candidate_count"], 2)
        self.assertIsNone(revised["answers"][0]["applicability_confirmation"])
        lines = []
        with patch("tools.licensing_cli.load_knowledge", return_value=(model, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[]), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "permit", "y", "1", "yes", "done"]), \
                patch("tools.licensing_cli._print_line", side_effect=lines.append):
            interactive, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(interactive["candidate_count"], 1)
        self.assertTrue(any("The compiled artifact being distributed is a copy" in line for line in lines))
        self.assertTrue(any("Source: sha256:e32379" in line for line in lines))

    def test_exact_binary_and_source_confirmation_excludes_under_user_assertion(self):
        for attribute in ("redistribute_binary", "redistribute_source"):
            with self.subTest(attribute=attribute):
                model, binding = snapshot(attribute)
                fact = model.candidates[0].facts[attribute][0]
                self.assertEqual(fact.state, "prohibit")
                self.assertEqual(fact.conditions, tuple(binding["conditions"]))
                session = SelectionSession(model)
                session.answer(attribute, "permit", strength="mandatory")
                self.assertEqual(outcome(session, attribute), "conditional")
                confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                                "conditions": list(reversed(binding["conditions"])), "confirmed": True}
                session.revise(attribute, "permit", applicability_confirmation=confirmation)
                self.assertEqual(outcome(session, attribute), "conflict")
                self.assertEqual(session.progress()["candidate_count"], 1)
                self.assertIn("your confirmed applicability", next(row for row in session.inspect_candidates()
                    if row["id"] == ENTITY)["evaluations"][attribute]["reason"])
                self.assertEqual(next(row for row in session.inspect_candidates() if row["id"] == OTHER)["evaluations"][attribute]["outcome"], "unknown")

    def test_unsure_preserves_confirmation_only_for_unchanged_scope(self):
        model, binding = snapshot()
        key = "redistribute_binary"
        dimension, value = "activity", binding["applicability"]["activity"]
        confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                        "conditions": binding["conditions"], "confirmed": True}
        for context in ({}, {dimension: value}):
            session = SelectionSession(model)
            session.answer(key, "permit", strength="mandatory", context=context,
                           applicability_confirmation=confirmation)
            self.assertEqual(outcome(session, key), "conflict")
            session.answer_applicability(key, dimension, None)
            expected = "conditional" if context else "conflict"
            self.assertEqual(outcome(session, key), expected)
            self.assertEqual(outcome(SelectionSession.from_saved(model, session.result()), key), expected)

    def test_revision_remove_and_no_preference_clear_exclusion(self):
        model, binding = snapshot()
        session = SelectionSession(model)
        confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                        "conditions": binding["conditions"], "confirmed": True}
        session.answer("redistribute_binary", "permit", strength="mandatory",
                       applicability_confirmation=confirmation)
        self.assertEqual(outcome(session, "redistribute_binary"), "conflict")
        session.revise("redistribute_binary", "permit")
        self.assertEqual(outcome(session, "redistribute_binary"), "conditional")
        session.revise("redistribute_binary", "permit", applicability_confirmation=confirmation)
        session.revise("redistribute_binary", "no_preference")
        self.assertEqual(outcome(session, "redistribute_binary"), "skipped")
        self.assertEqual(session.progress()["candidate_count"], 2)
        session.remove("redistribute_binary")
        session.answer("redistribute_binary", "permit", strength="mandatory")
        self.assertEqual(outcome(session, "redistribute_binary"), "conditional")

    def test_deactivation_discards_prior_confirmation(self):
        model, binding = snapshot()
        parent = AttributeDefinition("commercial_use", "synthetic", "Commercial?", 1,
                                     ("permit", "no_preference"))
        child = AttributeDefinition("redistribute_binary", "synthetic", "Share copies?", 1,
                                    ("permit", "prohibit", "no_preference"),
                                    activate_when={"commercial_use": ("permit",)})
        model = KnowledgeSnapshot(model.revision, (parent, child), model.candidates,
                                  model.qualification, model.source_commit)
        confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                        "conditions": binding["conditions"], "confirmed": True}
        session = SelectionSession(model)
        session.answer("commercial_use", "permit")
        session.answer("redistribute_binary", "permit", strength="mandatory",
                       applicability_confirmation=confirmation)
        self.assertEqual(outcome(session, "redistribute_binary"), "conflict")
        session.revise("commercial_use", "no_preference")
        self.assertIsNone(session.answers["redistribute_binary"].applicability_confirmation)
        self.assertEqual(session.progress()["candidate_count"], 2)
        session.revise("commercial_use", "permit")
        self.assertEqual(outcome(session, "redistribute_binary"), "conditional")

    def test_confirmation_cannot_override_a_contradictory_answer_scope(self):
        model, binding = snapshot()
        confirmation = {"claim": binding["claim"], "context": binding["applicability"],
                        "conditions": binding["conditions"], "confirmed": True}
        for field in ("edition", "material", "activity"):
            with self.subTest(field=field):
                session = SelectionSession(model)
                session.answer("redistribute_binary", "permit", strength="mandatory",
                               context={field: "other-situation"},
                               applicability_confirmation=confirmation)
                self.assertEqual(outcome(session, "redistribute_binary"), "inapplicable")
                self.assertEqual(session.progress()["candidate_count"], 2)
                session.revise("redistribute_binary", "permit",
                               context={field: binding["applicability"][field]},
                               applicability_confirmation=confirmation)
                self.assertEqual(session.progress()["candidate_count"], 1)

    def test_incomplete_or_wrong_confirmation_never_excludes(self):
        model, binding = snapshot()
        base = {"claim": binding["claim"], "context": binding["applicability"],
                "conditions": binding["conditions"], "confirmed": True}
        cases = [({**base, "context": {k: v for k, v in base["context"].items() if k != "activity"}}, "conditional"),
                 ({**base, "context": {**base["context"], "edition": "other-edition"}}, "inapplicable"),
                 ({**base, "conditions": base["conditions"][:-1]}, "conditional")]
        for confirmation, expected in cases:
            with self.subTest(expected=expected):
                session = SelectionSession(model)
                session.answer("redistribute_binary", "permit", strength="mandatory",
                               applicability_confirmation=confirmation)
                self.assertEqual(outcome(session, "redistribute_binary"), expected)
                self.assertEqual(session.progress()["candidate_count"], 2)

    def test_confirmation_requires_real_bool_and_unique_conditions(self):
        model, binding = snapshot()
        base = {"claim": binding["claim"], "context": binding["applicability"],
                "conditions": binding["conditions"], "confirmed": True}
        for confirmation in ({**base, "confirmed": "true"},
                             {**base, "confirmed": 1},
                             {**base, "conditions": base["conditions"] + [base["conditions"][0]]}):
            with self.assertRaises(DataError):
                SelectionSession(model).answer("redistribute_binary", "permit", strength="mandatory",
                                               applicability_confirmation=confirmation)

if __name__ == "__main__":
    unittest.main()
