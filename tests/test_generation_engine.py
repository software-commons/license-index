"""Synthetic qualification fixtures for the generation application engine."""

from hashlib import sha256
from itertools import product
from random import Random
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO

from tools.clause_library import ClauseError, ClauseLibrary
from tools.generation_engine import GenerationError, GenerationSession
from tools.li_install import InstallError
from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot, load_definitions
from tools.qualification import _binding_specs, _validate_entities
from tools.records import DataError, encode


MEANING = {"kind": "claim", "id": "synthetic-meaning", "revision": 1}
REUSE = {"kind": "claim", "id": "synthetic-reuse", "revision": 1}
COMPOSITION = {"kind": "claim", "id": "synthetic-composition", "revision": 1}
INTERACTION = {"kind": "claim", "id": "synthetic-interaction", "revision": 1}
SELECTED = [MEANING, REUSE, COMPOSITION, INTERACTION]
REVISION = "synthetic-qualification-fixture-v1"


def clause(identifier, text, expressions, *, requires=(), excludes=(), order=10):
    return {"id": identifier, "version": "1.0.0", "order": order,
            "text": text, "text_sha256": sha256(text.encode()).hexdigest(),
            "expresses": [{"attribute": attribute, "decision": decision}
                         for attribute, decision in expressions],
            "requires": list(requires), "excludes": list(excludes),
            "variables": ["COMMERCIAL_USE_THRESHOLD"]
                         if "{{COMMERCIAL_USE_THRESHOLD}}" in text else [],
            "qualifications": {"meaning": MEANING, "reuse": REUSE,
                               "composition": COMPOSITION},
            "reuse_scope": "compose", "source": {"kind": "synthetic-test"},
            "synthetic_entity": {"id": f"synthetic-{identifier}", "kind": "clause",
                                 "clause_key": identifier, "state": "active"}}


def definitions():
    return (
        AttributeDefinition(
            id="usage", category="usage", complexity=1,
            question="May recipients run the software?",
            options=("permit", "prohibit", "no_preference", "explicit_absence"),
            option_labels={"permit": "Permit running the software"},
        ),
        AttributeDefinition(
            id="commercial_use", category="commercial", complexity=1,
            question="May recipients use it commercially?",
            options=("permit", "prohibit", "conditional", "no_preference"),
            parameters={"threshold": {"type": "integer", "prompt": "What is the revenue threshold?",
                                      "required_when": ["conditional"], "min": 1}},
        ),
        AttributeDefinition(
            id="commercial_redistribution", category="commercial", complexity=2,
            question="May recipients redistribute it commercially?",
            options=("permit", "prohibit", "no_preference"),
            activate_when={"commercial_use": ("permit", "prohibit", "conditional")},
        ),
        AttributeDefinition(
            id="warranty", category="warranty", complexity=1,
            question="Should this draft include a warranty provision?",
            options=("require", "explicit_absence", "no_preference"),
        ),
    )


def library(*, extra_clauses=(), rules=(), equivalences=()):
    records = [
        clause("usage-grant", "Recipients may run this synthetic work.",
               [("usage", "permit")]),
        clause("commercial-threshold",
               "Commercial use is permitted only below {{COMMERCIAL_USE_THRESHOLD}} units.",
               [("commercial_use", "conditional")], order=20),
        *extra_clauses,
    ]
    data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
            "clauses": records, "rules": list(rules),
            "equivalences": list(equivalences)}
    return ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)


def session(*, rules=(), extra_clauses=()):
    return GenerationSession(definitions(), library(rules=rules, extra_clauses=extra_clauses),
                             knowledge_revision=REVISION, allow_synthetic=True)


def empty_live_library(data):
    """Keep questionnaire-only cases independent of the production catalog."""
    return ClauseLibrary({"schema_version": "1.0.0",
                          "knowledge_revision": data["knowledge_revision"],
                          "clauses": [], "rules": []})


class QuestionnaireTests(unittest.TestCase):
    def test_condition_must_appear_in_selected_clause_text(self):
        definition = AttributeDefinition(
            id="use_software", category="usage", question="Use?", complexity=1,
            options=("conditional", "no_preference"))
        record = clause("vague-use", "Use is permitted subject to a condition.",
                        [("use_software", "conditional")])
        checked = ClauseLibrary({"schema_version": "1.0.0",
                                 "knowledge_revision": REVISION,
                                 "clauses": [record], "rules": []},
                                selected_claims=SELECTED, synthetic=True)
        current = GenerationSession((definition,), checked,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("use_software", "conditional")
        current.answer("condition:use_software", "only for research")
        package = current.package()
        self.assertEqual(package["status"], "unsupported")
        self.assertIsNone(package["LICENSE"])
        self.assertTrue(any(row.get("parameter") == "condition"
                            for row in package["review.json"]["unsupported_provisions"]))
        self.assertEqual(current.next_question()["kind"], "unsupported")

    def test_upstream_revision_cannot_leak_grandchild_decision(self):
        chain = (
            AttributeDefinition(id="parent", category="chain", question="Parent?",
                                complexity=1, options=("permit", "prohibit", "no_preference")),
            AttributeDefinition(id="child", category="chain", question="Child?",
                                complexity=2, options=("permit", "prohibit", "no_preference"),
                                activate_when={"parent": ("permit",)}),
            AttributeDefinition(id="grandchild", category="chain", question="Grandchild?",
                                complexity=3, options=("require", "no_preference"),
                                activate_when={"child": ("permit",)}),
        )
        empty = ClauseLibrary({"schema_version": "1.0.0",
                               "knowledge_revision": REVISION,
                               "clauses": [], "rules": []})
        current = GenerationSession(chain, empty, knowledge_revision=REVISION)
        current.answer("category:chain", "specify")
        current.answer("parent", "permit")
        current.answer("child", "permit")
        current.answer("grandchild", "require")
        current.revise("parent", "prohibit")
        self.assertEqual([row["attribute"] for row in current.specification()["decisions"]],
                         ["parent"])
        self.assertTrue(any(row["id"] == "inactive-dependent-grandchild"
                            for row in current.analyze()["issues"]))
        self.assertEqual(current.next_question()["kind"], "resolution")

    def test_either_route_requires_version_and_acyclic_parents(self):
        rows = [
            {"id": "a", "category": "example", "question": "A?", "complexity": 1,
             "options": ["permit", "no_preference"],
             "activate_any": {"b": ["permit"]}},
            {"id": "b", "category": "example", "question": "B?", "complexity": 1,
             "options": ["permit", "no_preference"],
             "activate_any": {"a": ["permit"]}},
        ]
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "attributes.json"
            path.write_text(json.dumps({"version": "1.0.0", "attributes": rows}),
                            encoding="utf-8")
            with self.assertRaisesRegex(DataError, "requires question framework 1.1.0"):
                load_definitions(path)
            path.write_text(json.dumps({"version": "1.1.0", "attributes": rows}),
                            encoding="utf-8")
            with self.assertRaisesRegex(DataError, "cyclic licensing question activation"):
                load_definitions(path)

    def test_either_redistribution_route_activates_copy_duties(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        by_id = {item.id: item for item in shared}
        self.assertEqual(len(shared), 32)
        duty = by_id["provide_license_text_with_copies"]
        notice = by_id["pass_on_original_offer_notice"]
        for definition in (duty, notice):
            self.assertFalse(definition.applies({
                "redistribute_source": "prohibit", "redistribute_binary": "prohibit"}))
            self.assertTrue(definition.applies({
                "redistribute_source": "permit", "redistribute_binary": "prohibit"}))
            self.assertTrue(definition.applies({
                "redistribute_source": "prohibit", "redistribute_binary": "conditional"}))
            self.assertFalse(definition.applies({
                "redistribute_source": "no_preference", "redistribute_binary": "no_preference"}))
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:distribution", "specify")
        current.answer("redistribute_source", "prohibit")
        current.answer("redistribute_binary", "prohibit")
        with self.assertRaisesRegex(GenerationError, "not currently applicable"):
            current.answer(duty.id, "require")
        current.revise("redistribute_source", "permit")
        current.answer(duty.id, "require")
        current.answer(notice.id, "require")
        current.answer("category:attribution", "specify")
        current.answer("preserve_copyright_notice", "require")
        spec = current.specification()
        self.assertTrue({duty.id, notice.id, "preserve_copyright_notice"}
                        <= set(spec["relationships"]["requirements"]))
        self.assertIn("copyright holder if different", current.package()["summary.txt"])
        self.assertIn({"term": duty.id, "qualifies_any": ["redistribute_source"]},
                      spec["relationships"]["questionnaire_dependencies"])
        self.assertIn("does not authorize sharing", current.package()["summary.txt"])
        current.revise("redistribute_source", "prohibit")
        self.assertNotIn(duty.id, [item["attribute"]
                                   for item in current.specification()["decisions"]])
        self.assertIn(f"inactive-dependent-{duty.id}",
                      {item["id"] for item in current.analyze()["issues"]})
        current.revise("redistribute_binary", "conditional")
        self.assertIn(duty.id, [item["attribute"]
                                for item in current.specification()["decisions"]])
        self.assertIn({"term": duty.id, "qualifies_any": ["redistribute_binary"]},
                      current.specification()["relationships"]["questionnaire_dependencies"])
        current.revise(duty.id, "explicit_absence")
        omitted = current.specification()["relationships"]
        self.assertIn(duty.id, omitted["explicit_omissions"])
        self.assertNotIn(duty.id, [row["term"] for row in omitted["conditions"]])
        self.assertNotIn(duty.id, [row["term"] for row in
                                    omitted["questionnaire_dependencies"]])

    def test_explicit_absence_is_not_an_exception_or_remedy(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:termination", "specify")
        current.answer("termination_for_breach", "explicit_absence")
        current.answer("category:exceptions", "specify")
        current.answer("special_exception", "explicit_absence")
        links = current.specification()["relationships"]
        self.assertEqual(links["remedies"], [])
        self.assertEqual(links["exceptions"], [])
        self.assertTrue({"termination_for_breach", "special_exception"}
                        <= set(links["explicit_omissions"]))

    def test_category_gate_and_skip(self):
        current = session()
        self.assertEqual(current.next_question()["kind"], "category")
        current.answer("category:commercial", "no_preference")
        self.assertNotIn("commercial_use", current.specification()["relationships"]["grants"])
        with self.assertRaises(GenerationError):
            current.answer("commercial_use", "permit")
        current.revise("category:commercial", "specify")
        self.assertEqual(current.next_question()["id"], "commercial_use")
        current.answer("commercial_use", "conditional")
        self.assertEqual(current.next_question()["id"], "parameter:commercial_use:threshold")
        current.answer("parameter:commercial_use:threshold", 100)
        self.assertEqual(current.answers["commercial_use"]["parameters"]["threshold"], 100)
        current.revise("category:commercial", "no_preference")
        self.assertFalse(any(row["attribute"] == "commercial_use"
                             for row in current.specification()["decisions"]))

    def test_parameter_validation_and_explicit_absence_risk(self):
        current = session()
        current.answer("category:commercial", "specify")
        with self.assertRaises(GenerationError):
            current.answer("commercial_use", "conditional", parameters={"threshold": 0})
        current.answer("category:warranty", "specify")
        outcome = current.answer("warranty", "explicit_absence")
        self.assertTrue(any(row["id"] == "omitted-warranty"
                            for row in outcome["new_notifications"]))
        self.assertIn("warranty", current.specification()["relationships"]["explicit_omissions"])

    def test_revision_resolves_qualified_synthetic_conflict(self):
        rule = {"id": "commercial-conflict", "version": "1.0.0",
                "kind": "contradiction", "message": "These commercial choices conflict.",
                "when": [{"attribute": "commercial_use", "decision": "prohibit"},
                         {"attribute": "commercial_redistribution", "decision": "permit"}],
                "question_ids": ["commercial_use", "commercial_redistribution"],
                "qualification": INTERACTION}
        current = session(rules=[rule])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("commercial_redistribution", "permit")
        self.assertTrue(any(item["kind"] == "contradiction"
                            for item in current.analyze()["issues"]))
        current.revise("commercial_redistribution", "no_preference")
        self.assertFalse(any(item["kind"] == "contradiction"
                             for item in current.analyze()["issues"]))

    def test_conditional_choice_requests_missing_scope(self):
        condition = AttributeDefinition(
            id="special_use", category="usage", complexity=1,
            question="Should use depend on a condition?",
            options=("conditional", "no_preference"),
        )
        current = GenerationSession((condition,), library(), knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("special_use", "conditional")
        self.assertEqual(current.next_question()["id"], "condition:special_use")
        current.answer("condition:special_use", "Only in the stated project")
        self.assertFalse(any(item["kind"] == "ambiguous-condition"
                             for item in current.analyze()["issues"]))

    def test_structural_conflict_is_targeted_and_revision_resolves_it(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:usage", "specify")
        current.answer("use_software", "prohibit")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "permit")
        issue = current.next_question()
        self.assertEqual(issue["kind"], "resolution")
        self.assertEqual(issue["question_ids"], ["use_software", "commercial_use"])
        current.revise("commercial_use", "no_preference")
        self.assertFalse(any(row["id"] == "use-commercial"
                             for row in current.analyze()["issues"]))

    def test_detailed_condition_resolves_broad_conditional_scope(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        current.answer("commercial_revenue_threshold", "conditional",
                       parameters={"annual_revenue_usd": 100000,
                                   "measurement_period": "Previous twelve months"})
        self.assertFalse(any(row["kind"] == "ambiguous-condition"
                             and row["attribute"] == "commercial_use"
                             for row in current.analyze()["issues"]))

    def test_dependent_answer_conflicts_survive_upstream_revision(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        for category, parent, initial, child, child_decision, revised in (
                ("modification", "modify_software", "permit", "share_modifications",
                 "permit", "prohibit"),
                ("distribution", "redistribute_binary", "permit", "source_disclosure",
                 "require", "prohibit"),
                ("termination", "termination_for_breach", "require", "reinstatement_after_cure",
                 "permit", "explicit_absence")):
            with self.subTest(child=child):
                current = GenerationSession(shared, empty_live_library(data),
                                            knowledge_revision=data["knowledge_revision"])
                current.answer(f"category:{category}", "specify")
                current.answer(parent, initial)
                current.answer(child, child_decision)
                current.revise(parent, revised)
                issue_id = f"inactive-dependent-{child}"
                self.assertIn(issue_id, {row["id"] for row in current.analyze()["issues"]})
                self.assertEqual(current.next_question()["kind"], "resolution")
                current.remove(child)
                self.assertNotIn(issue_id, {row["id"] for row in current.analyze()["issues"]})
                self.assertFalse(any(row["id"] in {"modify-share", "binary-source",
                                                       "termination-reinstatement"}
                                     for row in current.analyze()["issues"]))

    def test_copyright_prohibition_conflicts_with_operational_grant(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:intellectual_property", "specify")
        current.answer("copyright_grant", "prohibit")
        current.answer("category:usage", "specify")
        current.answer("use_software", "permit")
        self.assertIn("copyright-use_software",
                      {row["id"] for row in current.analyze()["issues"]})


class ClauseTests(unittest.TestCase):
    def test_unselected_claim_and_digest_fail_closed(self):
        record = clause("test-clause", "Synthetic text.", [("usage", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": [], "equivalences": []}
        with self.assertRaises(ClauseError):
            ClauseLibrary(data, selected_claims=[MEANING], synthetic=True)
        record["text"] = "Changed text."
        with self.assertRaises(ClauseError):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

    def test_production_clause_requires_exact_structured_selected_claims(self):
        record = clause("test-clause", "Synthetic text.", [("usage", "permit")])
        entity_id = "123456789abc4def8abc123456789abc"
        record["entity_id"] = entity_id
        entity = {"id": entity_id, "kind": "clause", "state": "active",
                  "clause_key": record["id"],
                  "identity_claim": {"kind": "claim", "id": "test-clause-identity", "revision": 1}}
        identity = {**entity["identity_claim"], "subject": f"e-{entity_id}",
                    "predicate": "clause-identity", "polarity": "affirmative"}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        with self.assertRaises(ClauseError):
            ClauseLibrary(data, selected_claims=[MEANING, REUSE])

        def selected_row(ref, role, predicate, *, digest=None):
            record_digest = ClauseLibrary(data, selected_claims=[MEANING, REUSE, COMPOSITION],
                                          synthetic=True).clauses[record["id"]]["record_sha256"]
            binding = {"schema": "software-commons/clause-qualification-v1",
                       "role": role, "target_kind": "clause", "target_id": record["id"],
                       "target_version": record["version"],
                       "text_sha256": digest or record["text_sha256"],
                       "record_sha256": record_digest,
                       "source": record["source"]}
            if role == "reuse":
                binding["reuse_scope"] = "compose"
            return {**ref, "predicate": predicate, "category": "normative",
                    "polarity": "affirmative", "value": json.dumps(binding),
                    "subject": f"e-{entity_id}",
                    "scope": {"clause-id": record["id"],
                              "clause-version": record["version"],
                              **({"text-revision": record["text_sha256"],
                                  "material": "software", "activity": "use"}
                                 if role == "meaning" else {}),
                              **({"text-revision": record["text_sha256"],
                                  "rights-holder": "synthetic-owner", "reuse-action": "compose"}
                                 if role == "reuse" else {}),
                              **({"spec-revision": record_digest} if role == "composition" else {})}}

        meaning = selected_row(MEANING, "meaning", "clause-meaning")
        reuse = selected_row(REUSE, "reuse", "clause-reuse")
        composition = selected_row(COMPOSITION, "composition", "clause-composition")
        selected = [identity, meaning, reuse, composition]
        def checked(rows=selected, entities=(entity,)):
            return ClauseLibrary(data, selected_claims=rows, eligible_entities=entities)
        self.assertIn("test-clause", checked().clauses)
        with self.assertRaises(AttributeError):
            checked().synthetic = True
        unapproved = checked().compose({"usage": "permit"})
        self.assertIsNone(unapproved["text"])
        self.assertIn("whole-license composition profile",
                      unapproved["unsupported"][0]["reason"])
        changed_inventory = checked()
        changed_inventory.rules = ({"id": "rogue"},)
        with self.assertRaisesRegex(ClauseError, "validated composition rule inventory changed"):
            changed_inventory.compose({"usage": "permit"})
        with self.assertRaisesRegex(ClauseError, "affirmative"):
            checked([identity, {**meaning, "polarity": "negative"}, reuse, composition])
        with self.assertRaisesRegex(ClauseError, "affirmative"):
            checked([identity, meaning, {**reuse, "category": "descriptive"}, composition])
        with self.assertRaises(ClauseError):
            checked([identity, meaning, selected_row(REUSE, "reuse", "permission"), composition])
        with self.assertRaises(ClauseError):
            checked([identity, meaning, selected_row(REUSE, "reuse", "clause-reuse",
                                                     digest="0" * 64), composition])
        altered = selected_row(REUSE, "reuse", "clause-reuse")
        value = json.loads(altered["value"])
        value["record_sha256"] = "0" * 64
        altered["value"] = json.dumps(value)
        with self.assertRaises(ClauseError):
            checked([identity, meaning, altered, composition])
        with self.assertRaisesRegex(ClauseError, "not in the validated selection"):
            checked([identity, meaning, reuse])
        with self.assertRaisesRegex(ClauseError, "wrong subject"):
            checked([identity, {**meaning, "subject": "e-00000000000040008000000000000000"},
                     reuse, composition])
        with self.assertRaisesRegex(ClauseError, "wrong subject"):
            checked([identity, meaning, reuse,
                     {**composition, "subject": "e-00000000000040008000000000000000"}])
        stale = {**composition, "value": json.dumps({**json.loads(composition["value"]),
                                                     "record_sha256": "0" * 64})}
        with self.assertRaisesRegex(ClauseError, "exact target"):
            checked([identity, meaning, reuse, stale])
        with self.assertRaisesRegex(ClauseError, "matching accepted clause entity"):
            checked(entities=({**entity, "kind": "license"},))
        with self.assertRaisesRegex(ClauseError, "matching accepted clause entity"):
            checked(entities=())
        record["order"] += 1
        with self.assertRaisesRegex(ClauseError, "exact target"):
            checked()

    def test_clause_entities_are_distinct_from_license_candidates(self):
        def entity(identifier, kind, key=None):
            row = {"id": identifier, "kind": kind, "name": kind,
                   "state": "active", "identity_claim": {"kind": "claim",
                   "id": f"identity-{kind}", "revision": 1},
                   "candidate_ids": [identifier] if kind == "license" else [], "aliases": [],
                   "crosswalks": [], "relations": []}
            if key is not None:
                row["clause_key" if kind == "clause" else "profile_key"] = key
            return row
        license_entity = entity("11111111111141118111111111111111", "license")
        clause_entity = entity("22222222222242228222222222222222", "clause", "usage-grant")
        profile_entity = entity("33333333333343338333333333333333",
                                "composition-profile", "basic-profile")
        rows = [license_entity, clause_entity, profile_entity]
        _validate_entities({row["id"]: row for row in rows})
        self.assertEqual(next(_binding_specs(clause_entity))[1], "clause-identity")
        self.assertEqual(next(_binding_specs(profile_entity))[1],
                         "composition-profile-identity")
        snapshot = KnowledgeSnapshot.from_qualified_export(
            {"release": {"repository": "software-commons/license-index",
                         "synthetic": False, "outcome": "qualified",
                         "release": REVISION, "source_commit": "a" * 40},
             "entities": rows, "claims": []},
            definitions(), validated=True)
        self.assertEqual([row.id for row in snapshot.candidates], [license_entity["id"]])

    def test_global_rule_uses_profile_subject_and_distinct_scope(self):
        profile_id = "44444444444444448444444444444444"
        identity_ref = {"kind": "claim", "id": "profile-identity", "revision": 1}
        profile = {"id": profile_id, "kind": "composition-profile", "state": "active",
                   "profile_key": "basic-profile", "identity_claim": identity_ref}
        identity = {**identity_ref, "subject": f"e-{profile_id}",
                    "predicate": "composition-profile-identity", "polarity": "affirmative"}
        rule = {"id": "usage-rule", "version": "1.0.0", "kind": "require_answer",
                "when": [{"attribute": "usage", "decision": "permit"}],
                "question_ids": ["usage"], "message": "Review usage.",
                "profile_entity_id": profile_id, "profile_key": "basic-profile",
                "profile_version": "1.0.0", "qualification": INTERACTION}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [], "rules": [rule]}
        digest = ClauseLibrary(data, selected_claims=[INTERACTION],
                               synthetic=True).rules[0]["rule_sha256"]
        binding = {"schema": "software-commons/clause-qualification-v1",
                   "role": "composition", "target_kind": "composition-rule",
                   "target_id": rule["id"], "target_version": rule["version"],
                   "rule_sha256": digest, "profile_entity_id": profile_id,
                   "profile_key": rule["profile_key"],
                   "profile_version": rule["profile_version"]}
        selected = {**INTERACTION, "subject": f"e-{profile_id}",
                    "predicate": "rule-composition", "category": "normative",
                    "polarity": "affirmative", "value": json.dumps(binding),
                    "scope": {"profile-key": "basic-profile", "profile-version": "1.0.0",
                              "rule-id": "usage-rule", "rule-version": "1.0.0",
                              "spec-revision": digest}}
        def checked(claim=selected):
            return ClauseLibrary(data, selected_claims=[identity, claim],
                                 eligible_entities=[profile])
        self.assertEqual(checked().rules[0]["id"], "usage-rule")
        with self.assertRaisesRegex(ClauseError, "wrong predicate"):
            checked({**selected, "predicate": "clause-composition"})
        with self.assertRaisesRegex(ClauseError, "wrong subject"):
            checked({**selected, "subject": "e-00000000000040008000000000000000"})
        with self.assertRaisesRegex(ClauseError, "rule scope"):
            checked({**selected, "scope": {**selected["scope"],
                                           "profile-version": "2.0.0"}})

    def test_whole_profile_pins_ordered_clause_bytes_and_decisions(self):
        unruled = library()
        part = unruled.clauses["usage-grant"]
        rule = {
            "id": "only-usage-profile", "version": "1.0.0",
            "kind": "allow-composition", "message": "Exact whole-license profile.",
            "when": [{"attribute": "usage", "decision": "permit"}],
            "question_ids": [], "qualification": INTERACTION,
            "clauses": [{key: part[key] for key in
                         ("id", "version", "text_sha256", "record_sha256")}],
            "template_sha256": sha256((part["text"].rstrip() + "\n").encode()).hexdigest(),
        }
        checked = library(rules=(rule,))
        self.assertIn("Recipients may run", checked.compose({"usage": "permit"})["text"])
        extra = checked.compose({"usage": "permit", "commercial_use": "conditional"},
                                variables={"COMMERCIAL_USE_THRESHOLD": "100"})
        self.assertIsNone(extra["text"])
        self.assertIn("whole-license composition profile", extra["unsupported"][0]["reason"])
        current = GenerationSession(definitions(), checked,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        self.assertNotIn(rule["id"], {item["id"] for item in current.analyze()["issues"]})
        changed = clause("usage-grant", "Changed synthetic grant.", [("usage", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [changed], "rules": [rule]}
        with self.assertRaisesRegex(ClauseError, "profile clause bytes or record changed"):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

    def test_whole_profile_binds_explicit_attribute_and_category_omissions(self):
        part = library().clauses["usage-grant"]
        rule = {
            "id": "usage-with-omissions", "version": "1.0.0",
            "kind": "allow-composition", "message": "Exact reviewed omissions.",
            "when": [{"attribute": "usage", "decision": "permit"}],
            "omissions": [{"attribute": "warranty", "decision": "explicit_absence"}],
            "omitted_categories": ["commercial"],
            "question_ids": [], "qualification": INTERACTION,
            "clauses": [{key: part[key] for key in
                         ("id", "version", "text_sha256", "record_sha256")}],
            "template_sha256": sha256((part["text"].rstrip() + "\n").encode()).hexdigest(),
        }
        checked = library(rules=(rule,))
        exact = checked.compose({"usage": "permit", "warranty": "explicit_absence"},
                                omitted_categories=("commercial",))
        self.assertIn("Recipients may run", exact["text"])
        self.assertEqual(exact["applied_rule"]["id"], rule["id"])
        with self.assertRaisesRegex(ClauseError, "invalid explicit category omissions"):
            checked.compose({"usage": "permit", "warranty": "explicit_absence"},
                            omitted_categories=("commercial", "commercial"))
        for decisions, omitted in (
                ({"usage": "permit", "warranty": "no_preference"}, ("commercial",)),
                ({"usage": "permit", "warranty": "explicit_absence"}, ()),
                ({"usage": "permit", "warranty": "explicit_absence"},
                 ("commercial", "liability"))):
            with self.subTest(decisions=decisions, omitted=omitted):
                result = checked.compose(decisions, omitted_categories=omitted)
                self.assertIsNone(result["text"])
                self.assertIn("whole-license composition profile",
                              result["unsupported"][0]["reason"])
        current = GenerationSession(definitions(), checked,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:commercial", "explicit_absence")
        current.answer("category:warranty", "specify")
        current.answer("warranty", "explicit_absence")
        ready = current.package()
        self.assertEqual(ready["status"], "synthetic-test-only")
        self.assertEqual(ready["provenance.json"]["composition_rules"][0]["id"], rule["id"])
        current.revise("category:commercial", "no_preference")
        rejected = current.package()
        self.assertEqual(rejected["status"], "unsupported")
        self.assertEqual(rejected["provenance.json"]["composition_rules"], [])
        self.assertIsNone(rejected["provenance.json"]["license_sha256"])
        invalid = {**rule, "omissions": [
            {"attribute": "usage", "decision": "explicit_absence"}]}
        with self.assertRaisesRegex(ClauseError, "invalid or conflicting explicit omissions"):
            library(rules=(invalid,))

    def test_unused_variables_and_ambiguous_profiles_fail_closed(self):
        part = library().clauses["usage-grant"]
        base = {
            "version": "1.0.0", "kind": "allow-composition",
            "message": "Exact synthetic whole-license profile.",
            "when": [{"attribute": "usage", "decision": "permit"}],
            "question_ids": [], "qualification": INTERACTION,
            "clauses": [{key: part[key] for key in
                         ("id", "version", "text_sha256", "record_sha256")}],
            "template_sha256": sha256((part["text"].rstrip() + "\n").encode()).hexdigest(),
        }
        one = {**base, "id": "profile-one"}
        checked = library(rules=(one,))
        extra = checked.compose({"usage": "permit"}, variables={"UNUSED": "extra"})
        self.assertIsNone(extra["text"])
        self.assertIn("not used", extra["unsupported"][0]["reason"])
        drifted = library(rules=(one,))
        drifted.clauses["usage-grant"]["text"] = "Post-validation change."
        with self.assertRaisesRegex(ClauseError, "validated clause inventory changed"):
            drifted.compose({"usage": "permit"})
        two = {**base, "id": "profile-two"}
        ambiguous = library(rules=(one, two)).compose({"usage": "permit"})
        self.assertIsNone(ambiguous["text"])
        self.assertEqual(ambiguous["conflicts"][0]["rules"],
                         ["profile-one", "profile-two"])

    def test_dependency_cycle_and_incompatible_clauses_fail(self):
        one = clause("one", "One.", [("usage", "permit")], requires=["two"])
        two = clause("two", "Two.", [], requires=["one"])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [one, two], "rules": []}
        with self.assertRaises(ClauseError):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        opposite = clause("opposite", "Opposite.", [("commercial_use", "conditional")],
                          excludes=["usage-grant"])
        base = clause("usage-grant", "Use.", [("usage", "permit")])
        data["clauses"] = [opposite, base]
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        result = checked.compose({"usage": "permit", "commercial_use": "conditional"})
        self.assertTrue(result["conflicts"])
        self.assertIsNone(result["text"])

    def test_no_unqualified_fallback_for_unsupported_decision(self):
        result = library().compose({"usage": "prohibit"})
        self.assertIsNone(result["text"])
        self.assertEqual(result["unsupported"][0]["attribute"], "usage")

    def test_combinatorial_decisions_never_gain_unselected_provisions(self):
        checked = library()
        for use, commercial in product(("permit", "prohibit", "no_preference"),
                                       ("conditional", "permit", "no_preference")):
            with self.subTest(use=use, commercial=commercial):
                result = checked.compose({"usage": use, "commercial_use": commercial},
                                         variables={"COMMERCIAL_USE_THRESHOLD": "100"})
                supported = use in {"permit", "no_preference"} \
                    and commercial in {"conditional", "no_preference"} \
                    and (use == "permit" or commercial == "conditional")
                self.assertEqual(result["text"] is not None, supported)
                if result["text"]:
                    self.assertEqual("Recipients may run" in result["text"], use == "permit")
                    self.assertEqual("below 100" in result["text"], commercial == "conditional")

    def test_solver_tries_later_qualified_clause_when_first_conflicts(self):
        first = clause("first-use", "First usage text.", [("usage", "permit")],
                       excludes=["commercial-clause"], order=1)
        second = clause("second-use", "Second usage text.", [("usage", "permit")], order=2)
        commercial = clause("commercial-clause", "Commercial text.",
                            [("commercial_use", "conditional")], order=3)
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [first, second, commercial], "rules": []}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        result = checked.compose({"usage": "permit", "commercial_use": "conditional"})
        self.assertIsNotNone(result["text"])
        self.assertIn("Second usage", result["text"])
        self.assertNotIn("First usage", result["text"])


class PackageTests(unittest.TestCase):
    def ready(self):
        current = session()
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category in {"usage", "commercial"} else "no_preference")
        current.answer("usage", "permit")
        current.answer("commercial_use", "conditional", parameters={"threshold": 100})
        current.answer("commercial_redistribution", "no_preference")
        return current

    def test_later_selected_snapshot_keeps_exact_clause_revision(self):
        later = "later-selected-knowledge-release"
        current = GenerationSession(definitions(), library(),
                                    knowledge_revision=later, allow_synthetic=True)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category in {"usage", "commercial"} else "no_preference")
        current.answer("usage", "permit")
        current.answer("commercial_use", "conditional", parameters={"threshold": 100})
        current.answer("commercial_redistribution", "no_preference")
        package = current.package()
        self.assertEqual(package["provenance.json"]["knowledge_revision"], later)
        self.assertEqual(package["provenance.json"]["clause_knowledge_revision"], REVISION)
        self.assertEqual(current.state()["clause_knowledge_revision"], REVISION)

    def test_package_depends_on_final_decisions_not_edit_history(self):
        expected = self.ready().package()
        current = self.ready()
        choices = Random(707)
        for _ in range(32):
            operation = choices.randrange(4)
            if operation == 0:
                current.revise("commercial_use", "conditional",
                               parameters={"threshold": choices.randint(1, 10_000)})
                current.revise("commercial_use", "conditional",
                               parameters={"threshold": 100})
            elif operation == 1:
                current.revise("usage", "no_preference")
                current.revise("usage", "permit")
            elif operation == 2:
                current.revise("category:commercial", "no_preference")
                current.revise("category:commercial", "specify")
            else:
                current.revise("category:warranty", "explicit_absence")
                current.revise("category:warranty", "no_preference")
            self.assertEqual(current.package(), expected)

    def test_complete_deterministic_preview_and_install(self):
        current = self.ready()
        first = current.package()
        self.assertEqual(first, current.package())
        self.assertEqual(first["status"], "synthetic-test-only")
        self.assertIn("100", first["LICENSE"])
        self.assertIsNone(first["license.json"].get("spdx_id"))
        self.assertEqual(first["provenance.json"]["license_sha256"],
                         sha256(first["LICENSE"].encode("utf-8")).hexdigest())
        self.assertEqual(first["provenance.json"]["applied_variables"],
                         {"COMMERCIAL_USE_THRESHOLD": "100"})
        self.assertTrue(all("record_sha256" in row and "rendered_sha256" in row
                            for row in first["provenance.json"]["clauses"]))
        archive = current.package_archive(allow_synthetic=True)
        self.assertEqual(archive, current.package_archive(allow_synthetic=True))
        with ZipFile(BytesIO(archive)) as zipped:
            self.assertEqual(zipped.namelist(), ["LICENSE", "license.json", "summary.txt",
                                                  "provenance.json", "review.json"])
            self.assertEqual(zipped.read("LICENSE").decode("utf-8"), first["LICENSE"])
        installed = {}
        def safe_writer(path, content, *, force=False, dry_run=False):
            name = path.name
            if name in installed and not force and not dry_run:
                raise InstallError("existing output")
            if not dry_run:
                installed[name] = content
            return None
        output = Path.cwd() / "tests"
        with patch("tools.generation_engine.write_license", side_effect=safe_writer):
            preview = current.install_package(output, dry_run=True, allow_synthetic=True)
            self.assertEqual(len(preview["files"]), 5)
            self.assertFalse(installed)
            current.install_package(output, allow_synthetic=True)
            self.assertEqual(installed["LICENSE"].decode("utf-8"), first["LICENSE"])
            with self.assertRaises(GenerationError):
                current.install_package(output, allow_synthetic=True)
        with patch("tools.generation_engine.write_license", return_value=None) as writer:
            result = current.install_archive(Path.cwd() / "synthetic-package.zip",
                                             dry_run=True, allow_synthetic=True)
            self.assertEqual(result["sha256"], sha256(archive).hexdigest())
            self.assertEqual(writer.call_count, 1)
            self.assertEqual(writer.call_args.args[1], archive)

    def test_incomplete_and_unsupported_package_cannot_install(self):
        current = session()
        self.assertEqual(current.package()["status"], "incomplete")
        current.answer("category:usage", "specify")
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        current.answer("usage", "prohibit")
        self.assertEqual(current.package()["status"], "unsupported")
        with self.assertRaises(GenerationError):
            current.install_package(Path.cwd(), allow_synthetic=True)

    def test_exact_qualified_existing_alternative_is_lost_after_material_change(self):
        current = self.ready()
        spec = current.specification()
        digest = sha256(encode({"decisions": spec["decisions"],
                                "category_decisions": spec["category_decisions"],
                                "context": spec["context"]})).hexdigest()
        class StickyRoute(dict):
            def __deepcopy__(self, memo):
                return self

        alternative = {
            "spec_sha256": digest, "entity_id": "synthetic-existing-instrument",
            "identifier": "Synthetic-1.0", "qualification": INTERACTION,
            "text_route": StickyRoute(identifier="Synthetic-1.0", sha256="a" * 64),
        }
        current.library = library(equivalences=[alternative])
        self.assertEqual(current.package()["existing_alternative"], alternative)
        returned = current.package()
        returned["existing_alternative"]["text_route"]["sha256"] = "0" * 64
        self.assertEqual(current.package()["existing_alternative"]["text_route"]["sha256"],
                         "a" * 64)
        alternative["text_route"]["sha256"] = "b" * 64
        self.assertEqual(current.package()["existing_alternative"]["text_route"]["sha256"],
                         "a" * 64)
        with self.assertRaises(TypeError):
            current.specification(_composition={"text": "forged"})
        current.revise("commercial_use", "conditional", parameters={"threshold": 200})
        self.assertEqual(current.package()["existing_alternatives"], [])

    def test_live_definitions_with_empty_qualified_library_report_unsupported(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, empty_live_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        for category in current.categories:
            current.answer(f"category:{category}", "no_preference")
        package = current.package()
        self.assertEqual(package["status"], "unsupported")
        self.assertIsNone(package["LICENSE"])
        self.assertEqual(current.next_question()["kind"], "unsupported")


class ProfileDisclosureTests(unittest.TestCase):
    def test_applied_whole_profile_binds_combined_duty_and_application_checks(self):
        definitions = (
            AttributeDefinition(id="use", category="usage", complexity=1,
                                question="May recipients use it?",
                                options=("permit", "no_preference")),
            AttributeDefinition(id="copy_notice", category="distribution", complexity=1,
                                question="Must a notice accompany copies?",
                                options=("require", "no_preference")),
        )
        parts = [clause("use-grant", "Synthetic use grant.", [("use", "permit")], order=1),
                 clause("copy-duty", "Synthetic copy duty.",
                        [("copy_notice", "require")], order=2)]
        base = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                              "clauses": parts, "rules": []},
                             selected_claims=SELECTED, synthetic=True)
        ordered = [base.clauses[part["id"]] for part in parts]
        rule = {"id": "combined-duty", "version": "1.0.0",
                "kind": "allow-composition", "message": "Exact synthetic profile.",
                "when": [{"attribute": "use", "decision": "permit"},
                         {"attribute": "copy_notice", "decision": "require"}],
                "question_ids": [], "qualification": INTERACTION,
                "clauses": [{key: part[key] for key in
                             ("id", "version", "text_sha256", "record_sha256")}
                            for part in ordered],
                "template_sha256": sha256(
                    "Synthetic use grant.\n\nSynthetic copy duty.\n".encode()).hexdigest(),
                "profile_disclosures": [{
                    "id": "copy-delivery", "related_answers": ["use"],
                    "applies_to": {"event": "actual_distribution", "quantifier": "each_copy",
                                   "material": "covered_software"},
                    "requires_all": ["copy_notice"],
                    "delivery_alternatives": ["with_copy", "accessible_documentation"],
                    "summary": "A notice accompanies each covered copy.",
                    "consequence": "A copy without the notice is outside this grant for that act.",
                    "application_prerequisites": ["Identify the covered copy and its notice."],
                    "attribute_limits": [
                        {"attribute": "use", "scope": "Only covered synthetic material."}],
                    "recipient_reliance": {
                        "when": "deficient_copy", "evidence_source": "independent_evidence",
                        "requires_all": ["authorized_offer", "material_coverage"],
                        "effect": "A recipient needs both independent facts.",
                        "onward_distribution": "A later copy still needs the notice.",
                    },
                }]}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": parts, "rules": [rule]}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        digest = checked.rules[0]["rule_sha256"]
        current = GenerationSession(definitions, checked,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("use", "permit")
        current.answer("category:distribution", "specify")
        current.answer("copy_notice", "require")
        package = current.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual(package["provenance.json"]["composition_rules"][0]["rule_sha256"],
                         digest)
        self.assertEqual(package["license.json"]["profile_disclosures"][0]["requires_all"],
                         ["copy_notice"])
        condition = package["license.json"]["relationships"]["conditions"][-1]
        self.assertEqual(condition["applies_to"]["event"], "actual_distribution")
        self.assertEqual(condition["related_answers"], ["use"])
        self.assertEqual(condition["delivery_alternatives"],
                         ["with_copy", "accessible_documentation"])
        self.assertEqual(package["license.json"]["relationships"]["recipient_reliance"][0]
                         ["requires_all"], ["authorized_offer", "material_coverage"])
        self.assertIn("A notice accompanies each covered copy.", package["summary.txt"])
        self.assertEqual(package["review.json"]["application_prerequisites"][0]["check"],
                         "Identify the covered copy and its notice.")
        self.assertEqual(package["review.json"]["recipient_reliance"][0]["evidence_source"],
                         "independent_evidence")
        self.assertEqual(next(row["profile_scope"] for row in
                              package["license.json"]["decisions"]
                              if row["attribute"] == "use"),
                         "Only covered synthetic material.")
        self.assertIn("Synthetic profile scope: Only covered synthetic material.",
                      package["summary.txt"])
        self.assertNotIn("Qualified profile scope:", package["summary.txt"])
        self.assertNotIn("Should synthetic use be permitted?", package["summary.txt"])
        self.assertNotIn("qualifies_any", str(package["license.json"]["relationships"]["conditions"]))
        self.assertIn("A recipient needs both independent facts.", package["summary.txt"])
        author_credit = AttributeDefinition(
            id="author_credit", category="attribution", complexity=1,
            question="Should distributors give separate author credit?",
            options=("require", "explicit_absence", "no_preference"))
        scoped_rule = json.loads(json.dumps(rule))
        scoped_rule["omissions"] = [
            {"attribute": "author_credit", "decision": "explicit_absence"}]
        scoped_rule["profile_disclosures"][0]["attribute_limits"].append({
            "attribute": "author_credit",
            "scope": ("No separate affirmative credit duty is added; a required "
                      "supplied notice containing credit must still accompany a copy.")})
        scoped_library = ClauseLibrary({**data, "rules": [scoped_rule]},
                                       selected_claims=SELECTED, synthetic=True)
        scoped_session = GenerationSession(
            (*definitions, author_credit), scoped_library,
            knowledge_revision=REVISION, allow_synthetic=True)
        for category in ("usage", "distribution", "attribution"):
            scoped_session.answer(f"category:{category}", "specify")
        scoped_session.answer("use", "permit")
        scoped_session.answer("copy_notice", "require")
        scoped_session.answer("author_credit", "explicit_absence")
        scoped_package = scoped_session.package()
        self.assertEqual(scoped_package["status"], "synthetic-test-only")
        self.assertIn("author_credit", scoped_package["license.json"]
                      ["relationships"]["explicit_omissions"])
        self.assertIn("Synthetic profile scope: No separate affirmative credit duty",
                      scoped_package["summary.txt"])
        self.assertNotIn("Should distributors give separate author credit?",
                         scoped_package["summary.txt"])
        conditional_definitions = (
            AttributeDefinition(id="use", category="usage", complexity=1,
                                question="May recipients use it under a condition?",
                                options=("conditional", "no_preference")),
            definitions[1],
        )
        conditional_parts = [clause("use-grant", "Synthetic use grant.",
                                    [("use", "conditional")], order=1), parts[1]]
        conditional_base = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": conditional_parts, "rules": []},
            selected_claims=SELECTED, synthetic=True)
        conditional_rule = json.loads(json.dumps(rule))
        conditional_rule["when"][0]["decision"] = "conditional"
        conditional_rule["clauses"] = [
            {key: conditional_base.clauses[part["id"]][key]
             for key in ("id", "version", "text_sha256", "record_sha256")}
            for part in conditional_parts]
        without_profile = GenerationSession(
            conditional_definitions, conditional_base,
            knowledge_revision=REVISION, allow_synthetic=True)
        without_profile.answer("category:usage", "specify")
        without_profile.answer("use", "conditional")
        without_profile.answer("category:distribution", "specify")
        without_profile.answer("copy_notice", "require")
        self.assertEqual(without_profile.next_question()["id"], "condition:use")
        self.assertTrue(any(issue["kind"] == "ambiguous-condition"
                            for issue in without_profile.analyze()["issues"]))
        conditional_library = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": conditional_parts, "rules": [conditional_rule]},
            selected_claims=SELECTED, synthetic=True)
        conditional_session = GenerationSession(
            conditional_definitions, conditional_library,
            knowledge_revision=REVISION, allow_synthetic=True)
        conditional_session.answer("category:usage", "specify")
        conditional_session.answer("use", "conditional")
        self.assertEqual(conditional_session.next_question()["id"],
                         "category:distribution")
        conditional_session.answer("category:distribution", "specify")
        conditional_session.answer("copy_notice", "require")
        self.assertIsNone(conditional_session.next_question())
        conditional_package = conditional_session.package()
        self.assertEqual(conditional_package["status"], "synthetic-test-only")
        self.assertIn("use", conditional_package["license.json"]["relationships"]
                      ["conditional_terms"])
        self.assertFalse(any(issue["kind"] == "ambiguous-condition"
                             for issue in conditional_package["review.json"]["issues"]))
        rule["profile_disclosures"][0]["summary"] = "Unreviewed post-load drift."
        self.assertIn("A notice accompanies each covered copy.", current.package()["summary.txt"])
        self.assertNotIn("Unreviewed post-load drift.", current.package()["summary.txt"])
        pinned_disclosure = checked.rules[0]["profile_disclosures"]
        checked.rules[0]["profile_disclosures"] = "[]"
        with self.assertRaisesRegex(ClauseError, "validated composition rule inventory changed"):
            current.package()
        checked.rules[0]["profile_disclosures"] = pinned_disclosure
        clean = current.package()
        clean["provenance.json"]["composition_rules"][0]["qualification"]["id"] = "mutated"
        self.assertNotEqual(current.package()["provenance.json"]["composition_rules"][0]
                            ["qualification"]["id"], "mutated")
        saved_rules = checked.rules
        checked.rules = ()
        with self.assertRaisesRegex(ClauseError, "validated composition rule inventory changed"):
            current.package()
        checked.rules = saved_rules
        saved_kind = checked.rules[0]["kind"]
        checked.rules[0]["kind"] = "risk"
        with self.assertRaisesRegex(ClauseError, "validated composition rule inventory changed"):
            current.package()
        checked.rules[0]["kind"] = saved_kind
        saved_claim = checked.clauses["use-grant"]["qualifications"]["meaning"]
        checked.clauses["use-grant"]["qualifications"]["meaning"] = {**saved_claim, "id": "mutated"}
        with self.assertRaisesRegex(ClauseError, "validated clause inventory changed"):
            current.package()
        checked.clauses["use-grant"]["qualifications"]["meaning"] = saved_claim
        self.assertEqual(current.package()["status"], "synthetic-test-only")
        with self.assertRaises(AttributeError):
            checked.synthetic = False
        self.assertEqual(current.package()["status"], "synthetic-test-only")
        altered = {**rule, "profile_disclosures": [
            {**rule["profile_disclosures"][0], "summary": "Different legal effect."}]}
        changed = ClauseLibrary({**data, "rules": [altered]},
                                selected_claims=SELECTED, synthetic=True)
        self.assertNotEqual(changed.rules[0]["rule_sha256"], digest)
        invalid = {**rule, "profile_disclosures": [
            {**rule["profile_disclosures"][0], "requires_all": ["use"]}]}
        wrong_event = {**rule, "profile_disclosures": [
            {**rule["profile_disclosures"][0], "applies_to": {"event": "", "quantifier": "each_copy", "material": "covered_software"}}]}
        with self.assertRaisesRegex(ClauseError, "disclosure differs"):
            ClauseLibrary({**data, "rules": [wrong_event]},
                          selected_claims=SELECTED, synthetic=True)
        with self.assertRaisesRegex(ClauseError, "disclosure differs"):
            ClauseLibrary({**data, "rules": [invalid]},
                          selected_claims=SELECTED, synthetic=True)
        current.revise("copy_notice", "no_preference")
        withdrawn = current.package()
        self.assertIsNone(withdrawn["LICENSE"])
        self.assertEqual(withdrawn["license.json"]["profile_disclosures"], [])
        self.assertEqual(withdrawn["review.json"]["application_prerequisites"], [])



if __name__ == "__main__":
    unittest.main()
