"""CLI presentation tests and selected release consumer regressions."""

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


def generation_inputs():
    return {"claims": [], "questions": (ROOT / "licensing/attributes/v1.json").read_bytes(),
            "clauses": (ROOT / "licensing/clauses/v1.json").read_bytes()}


class LicensingCliTests(unittest.TestCase):
    def test_archive_replays_claims_and_entities_without_policy_authority(self):
        from tools.licensing_cli import _replay_archive
        from tools.licensing_framework import ATTRIBUTE_SCHEMA
        from tools.qualification import _canonical, _claim_value
        from tools.records import encode
        from tools.selection_engine import SelectionSession

        identity = "0" * 12 + "40008000" + "0" * 12
        ref = {"kind": "claim", "id": "fixture-identity", "revision": 1}
        grant = dict(ref, id="fixture-use")
        fields = {"kind": "license", "name": "Fixture", "state": "active"}
        entity = dict(fields, id=identity, identity_claim=ref, aliases=[], relations=[],
                      candidate_ids=[identity], crosswalks=[])
        base = dict(subject="e-" + identity, polarity="affirmative", conditions=[], scope={})
        claims = [
            {"claim": {**base, **ref, "predicate": "instrument-identity", "modality": "descriptive",
                       "value": _claim_value(fields)}},
            {"claim": {**base, **grant, "predicate": "permission", "category": "normative",
                       "scope": {"licensing-attribute": "use"}, "statement": "Fixture permits use.",
                       "value": _claim_value({"schema": ATTRIBUTE_SCHEMA, "state": "permit"})}},
        ]
        definition = AttributeDefinition("use", "example", "Use?", 1, ("permit", "no_preference"))
        report = {"repository": "software-commons/license-index", "synthetic": False,
                  "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
                  "source_commit": "a" * 40, "claims": [ref, grant],
                  "artifacts": [{"path": "sces/releases/fixture/claims.json",
                                 "sha256": sha256(_canonical(claims)).hexdigest()}]}
        manifest = dict(qualification_report=report, release="fixture", source_commit="a" * 40)
        export = {"release": report, "entities": [entity], "claims": claims}
        payload = encode(KnowledgeSnapshot._project_records(
            export, (definition,), (), "selected-sces").to_dict())

        def replay(items, raw=payload, row=entity):
            return _replay_archive(manifest, [row], items, (definition,), (), raw)

        snapshot = replay(claims)
        self.assertEqual(snapshot.qualification, "archive-observation")
        self.assertEqual(snapshot.candidates[0].facts["use"][0].qualification, "archive-observation")
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertIsNone(session.result()["recommended"])
        self.assertEqual(session.result()["status"], "unverified_archive")
        for items in ([], claims[:1]):
            with self.assertRaises(DataError):
                replay(items)
        with self.assertRaises(DataError):
            replay(claims, row=dict(entity, name="Changed"))
        with self.assertRaises(DataError):
            replay(claims, payload.replace(b"Fixture permits", b"Fixture prohibits"))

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

    def test_openldap_notice_requires_evidence_for_requested_context(self):
        from tempfile import TemporaryDirectory

        release = ROOT / "research/qualification/held-adaptive-0-2-72"
        row, = [item for item in json.loads((release / "claims.json").read_bytes())
                if item["claim"]["id"] == "oldap-2-8-source-notice-normalized-attribute"]
        claim = row["claim"]
        self.assertEqual(claim["revision"], 1)
        entity = claim["subject"][2:]
        key = claim["scope"]["licensing-attribute"]
        export = {
            "release": json.loads((release / "qualification.json").read_bytes()),
            "claims": [row],
            "entities": [json.loads((ROOT / "registry/entities" / entity[:2] / (entity + ".json")).read_bytes())],
        }
        snapshot = KnowledgeSnapshot._project_records(
            export, load_definitions(ROOT / "licensing/attributes/v1.json"), (), "selected-sces")
        fact, = snapshot.candidates[0].facts[key]
        self.assertEqual(len(fact.conditions), 2)
        for extra, expected in [
            ({}, "supported"),
            ({"edition": fact.scope["edition"]}, "supported"),
            ({"representation": "unbound"}, "unknown"),
            ({"future-scope": "unbound"}, "unknown"),
            ({"representation": "unbound", "activity": "other"}, "inapplicable"),
        ]:
            with self.subTest(extra=extra), TemporaryDirectory() as directory:
                answers = Path(directory) / "answers.json"
                answers.write_text(json.dumps([{
                    "attribute_id": key, "state": "conditional", "strength": "mandatory",
                    "conditions": fact.conditions, "context": {**fact.applicability, **extra},
                }]), encoding="utf-8")
                with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
                    result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                        policy=None, answers=answers, json=True))
                evaluation = result["best_supported"][0]["evaluations"][key]
                self.assertEqual(evaluation["outcome"], expected)
                if expected == "unknown":
                    self.assertIsNone(result["recommended"])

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

    def test_generate_can_revise_after_skipping_last_category(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A"},
        ), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, generation_inputs())), \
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
                   return_value=(snapshot, generation_inputs())), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, human = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertIsNone(result["package"]["LICENSE"])
        self.assertTrue(any(row.get("attribute") == "use_software"
                            for row in result["package"]["review.json"]["unsupported_provisions"]))
        self.assertIn("Generation status: incomplete", human)

    def test_archived_generate_preview_preserves_evidence_status(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot(REVISION, definitions, (), "archive-observation", "a" * 40)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, generation_inputs())):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=True, write=False, archive=None))
        package = result["package"]
        self.assertEqual(package["status"], "incomplete")
        self.assertIsNone(package["LICENSE"])
        self.assertEqual(package["provenance.json"]["qualification"], "archive-observation")
        self.assertEqual(package["existing_alternatives"], [])

    def test_generate_replay_can_remove_an_answer(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
            {"action": "remove", "question_id": "use_software"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, generation_inputs())), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertFalse(result["package"]["license.json"]["decisions"])
        self.assertEqual(result["next_question"]["id"], "use_software")


if __name__ == "__main__":
    unittest.main()
