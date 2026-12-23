"""Synthetic qualification fixtures for the generation application engine."""

from hashlib import sha256
from itertools import product
from random import Random
import json
from pathlib import Path
from threading import Event, Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO
from tempfile import TemporaryDirectory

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


def session(*, rules=(), extra_clauses=(), equivalences=()):
    return GenerationSession(definitions(), library(rules=rules, extra_clauses=extra_clauses,
                                                    equivalences=equivalences),
                             knowledge_revision=REVISION, allow_synthetic=True)


def unqualified_shipped_library(data):
    """Exercise questions without asserting unselected production clause rights."""
    return ClauseLibrary({"schema_version": data["schema_version"],
                          "knowledge_revision": data["knowledge_revision"],
                          "clauses": [], "rules": [], "equivalences": []})



class InherentPermissionTests(unittest.TestCase):
    """Only an explicitly linked grant may accommodate a narrower skipped use."""

    def test_two_inherent_permissions_require_active_parents_and_preserve_intent(self):
        class LinkedFixture(ClauseLibrary):
            def _validate_clause(self, raw):
                row = super()._validate_clause(raw)
                assert self.synthetic
                row["inherent_permissions"] = {
                    key: {"attribute": key, "requires": ["run", "business"],
                          "message": f"The fixture also covers {key}."}
                    for key in ("internal", "remote")}
                return row

        terms = tuple(AttributeDefinition(
            id=key, category=category, complexity=1, question=f"Allow {key}?",
            options=("permit", "prohibit", "conditional", "no_preference"))
            for key, category in (("run", "usage"), ("business", "commercial"),
                                  ("internal", "commercial"), ("remote", "network")))
        unit = clause("combined", "Synthetic grant for all uses.",
                      [(d.id, "permit") for d in terms])
        model = LinkedFixture({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                               "clauses": [unit], "rules": [], "equivalences": []},
                              selected_claims=SELECTED, synthetic=True)
        variants = ("permit", "no_preference", "unanswered", "prohibit", "conditional",
                    "skip_category", "omit_category")
        outputs = {}
        for internal, remote in product(variants, repeat=2):
            with self.subTest(internal=internal, remote=remote):
                current = GenerationSession(terms, model, knowledge_revision=REVISION,
                                            allow_synthetic=True)
                current.answer("category:usage", "specify")
                current.answer("run", "permit")
                for key, mode in (("internal", internal), ("remote", remote)):
                    category = "category:" + current.by_id[key].category
                    if mode in ("skip_category", "omit_category"):
                        current.answer(category, "no_preference" if mode == "skip_category"
                                       else "explicit_absence")
                        continue
                    current.answer(category, "specify")
                    if key == "internal":
                        current.answer("business", "permit")
                    if mode != "unanswered":
                        current.answer(key, mode, parameters=(
                            {"condition": "Only on owned equipment"} if mode == "conditional" else None))
                # Skipping the commercial category also skips a required parent.
                valid = (internal in ("permit", "no_preference")
                         and remote in ("permit", "no_preference", "skip_category"))
                package = current.package()
                self.assertEqual(package["LICENSE"] is not None, valid)
                if not valid:
                    continue
                spec = package["license.json"]
                grants = {r["attribute"] for r in spec["decisions"] if r["decision"] == "permit"}
                self.assertEqual(grants, {"run", "business"} | {
                    key for key, mode in (("internal", internal), ("remote", remote)) if mode == "permit"})
                effects = {r["attribute"]: r["individual_answer"] for r in package["review.json"]["risks"]
                           if r["id"].startswith("grant-effect:")}
                self.assertEqual(effects, {"internal": internal,
                                           "remote": None if remote == "skip_category" else remote})
                restored = GenerationSession.from_checkpoint(
                    terms, model, current.checkpoint(), knowledge_revision=REVISION, allow_synthetic=True)
                self.assertEqual(restored.package(), package)
                outputs[internal, remote] = package
        self.assertEqual(len(outputs), 6)
        self.assertEqual(len({pkg["LICENSE"] for pkg in outputs.values()}), 1)
        self.assertEqual(len({encode(pkg["license.json"]) for pkg in outputs.values()}), 6)

    @staticmethod
    def example(*alternatives, rules=()):
        class Fixture(ClauseLibrary):
            def _validate_clause(self, raw):
                row = super()._validate_clause(raw)
                assert self.synthetic
                if row["id"] != "broad":
                    return row
                row["inherent_permissions"] = {
                    "commercial_use": {"attribute": "commercial_use", "requires": ["usage"],
                                       "message": "The broad grant includes commercial use."}}
                return row

        unit = clause("broad", "Recipients may run this example for any purpose.",
                      [("usage", "permit"), ("commercial_use", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [unit, *alternatives], "rules": list(rules), "equivalences": []}
        lib = Fixture(data, selected_claims=SELECTED, synthetic=True)
        current = GenerationSession(definitions(), lib, knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        return current

    def test_choose_rejected_permission_is_a_reminder_only(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        claim = {"kind": "claim", "id": "commercial-offer", "revision": 1}
        fact = AttributeFact("permit", conditions=("Under the offer.",), claim=claim,
                             projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(REVISION, definitions(), (
            LicenseCandidate("a", "Offer", "1", (), {"commercial_use": (fact,)}),), "synthetic")
        choose = SelectionSession(snapshot)
        decision = {"claim": claim, "conditions": list(fact.conditions), "context": {},
                    "requested_conditions": ["Trial only."], "reject_grant": True}
        choose.answer("commercial_use", "conditional", strength="mandatory",
                      conditions=["Trial only."], applicability_confirmation=decision)
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        before = session.checkpoint()
        review = session.review_selection(choose)
        from tools.licensing_cli import _format_package_selection
        preview = {"member_clauses": ["broad"]}
        proposed = session.review_package_selection(choose, preview)
        row, = proposed["mandatory"]
        self.assertEqual(row["rejected_grants"], [decision])
        self.assertEqual(row["rejected_grant_evidence"], review["decisions"][0]["rejected_grant_evidence"])
        text = _format_package_selection(proposed)
        self.assertIn("commercial_use [broad]", text)
        self.assertIn("commercial-offer@1", text)
        self.assertIn("Under the offer.", text)
        self.assertEqual(text.count("Trial only."), 1)
        row["rejected_grants"][0]["conditions"].clear()
        self.assertEqual(review["decisions"][0]["rejected_grants"], [decision])
        self.assertIn("commercial-offer@1", _format_selection_review(review))
        self.assertEqual(session.checkpoint(), before)
        self.assertEqual(review["decisions"][0]["status"], "open")
        evidence, = review["decisions"][0]["rejected_grant_evidence"]
        self.assertEqual(evidence["facts"], [fact.to_dict()])
        self.assertEqual(evidence["outcome"], "conflict")
        self.assertIn("Existing offer from Offer (1) [a]", _format_selection_review(review))
        self.assertIn("Under the offer.", _format_selection_review(review))
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        package = session.package()
        from tools.licensing_cli import _focus_generation_profile
        choose.answer("usage", "permit", strength="preference")
        original = session.compare_profile("a")
        linked = session.compare_profile("a", selection=choose)
        focused = _focus_generation_profile(linked, "commercial_use", snapshot)
        evaluation, = focused["choose_evaluations"]
        self.assertEqual(evaluation["outcome"], "conflict")
        self.assertEqual(evaluation["answer"]["applicability_confirmation"], decision)
        self.assertEqual(len(linked.pop("choose_evaluations")), 2)
        self.assertEqual(original, linked)
        with self.assertRaisesRegex(GenerationError, "same knowledge snapshot"):
            session.compare_profile("a", selection=SelectionSession(
                KnowledgeSnapshot(REVISION, definitions(), (), "synthetic")))
        choose.answer("usage", "no_preference")
        self.assertEqual(len(session.compare_profile("a", selection=choose)["choose_evaluations"]), 1)
        rendered = session.review_selection(choose)
        self.assertEqual(rendered["decisions"][0]["rendered_clauses"], ["broad"])
        self.assertIn("may still grant the same permission", _format_selection_review(rendered))
        focused = _format_selection_review(rendered, attribute="commercial_use")
        unit, = [u for u in rendered["draft_evidence"] if u["id"] == "broad"]
        self.assertIn(unit["rendered_text"], focused)
        self.assertIn(unit["rendered_sha256"], focused)
        self.assertIn("Existing offer from Offer", focused)
        self.assertIn("Other terms may change", focused)
        self.assertNotIn("Additional terms in LICENSE", focused)
        self.assertEqual(rendered, session.review_selection(choose))
        choose.revise("commercial_use", "permit", strength="mandatory",
                      applicability_confirmation=dict(decision, requested_conditions=[]))
        required = session.review_selection(choose)
        self.assertIn("purpose and duration", _format_selection_review(required))
        self.assertNotIn("may still grant the same permission", _format_selection_review(required))
        choose.revise("commercial_use", "permit", strength="mandatory")
        self.assertNotIn("rejected_grants", session.review_package_selection(choose, preview)["mandatory"][0])
        self.assertNotIn("rejected_grant_evidence", session.review_selection(choose)["decisions"][0])
        self.assertEqual(package, session.package())

    def test_choose_review_discloses_unasked_terms_and_skipped_permissions_only_after_rendering(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [], revision=REVISION)
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        choose = SelectionSession(snapshot)
        choose.answer("commercial_use", "no_preference")
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        self.assertEqual(session.review_selection(choose)["additional_terms"], [])
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        before = session.package()
        review = session.review_selection(choose)
        self.assertEqual(review["decisions"], [])
        indirect, direct = review["additional_terms"]
        self.assertEqual(indirect["choose_status"], "no_preference")
        self.assertEqual(indirect["attribute_id"], "commercial_use")
        self.assertEqual(indirect["rendered_clauses"], ["broad"])
        self.assertIsNone(indirect["draft_decision"])
        self.assertEqual(direct["attribute_id"], "usage")
        self.assertEqual(direct["choose_status"], "unanswered")
        self.assertEqual(direct["decision_clauses"], ["broad"])
        text = _format_selection_review(review)
        self.assertIn("commercial_use (Choose: no preference)", text)
        self.assertIn("Included permission:", text)
        self.assertIn("usage (Choose: unanswered)", text)
        unit, = review["draft_evidence"]
        self.assertEqual(text.count(unit["rendered_sha256"]), 1)
        choose.revise("commercial_use", "prohibit", strength="mandatory")
        self.assertEqual(session.review_selection(choose)["additional_terms"], [direct])
        self.assertEqual(before, session.package())

    def test_package_review_keeps_scoped_matches_and_preferences_open(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_package_selection
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [], revision=REVISION)
        choose = SelectionSession(snapshot)
        choose.answer("usage", "permit", strength="mandatory", context={"activity": "internal"})
        choose.answer("commercial_use", "permit", strength="mandatory", context_actions={"material": ["code"]})
        choose.answer("warranty", "require", strength="preference")
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        preview = {"member_clauses": ["broad"]}
        pre = session.review_package_selection(choose, preview)
        self.assertEqual([r["status"] for r in pre["mandatory"]], ["check_conditions"] * 2)
        self.assertEqual(pre["preferences"][0]["status"], "no_linked_decision")
        text = _format_package_selection(pre)
        for part in ("internal", "code", "Choose preference · warranty", "No package decision linked"):
            self.assertIn(part, text)
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        self.assertEqual(session.review_selection(choose)["mandatory_review"],
                         {"check_grant_conditions": ["commercial_use"], "check_decision_conditions": ["usage"]})
        choose.answer("warranty", "no_preference")
        choose.answer("commercial_use", "conditional", strength="preference", conditions=["Trial only"])
        review = session.review_package_selection(choose, preview)
        preference, = review["preferences"]
        self.assertEqual(preference["status"], "check_conditions")
        self.assertEqual([r["attribute_id"] for r in review["mandatory"]], ["usage"])
        text = _format_package_selection(review)
        self.assertIn("Trial only", text)
        self.assertIn("Proposed permit (included permission) [broad]", text)

    def test_package_selection_checks_included_permissions_before_any_answers(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_package_selection
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [], revision=REVISION)
        choose = SelectionSession(snapshot)
        choose.answer("commercial_use", "prohibit", strength="mandatory")
        choose.answer("usage", "permit", strength="preference")
        choose.answer("warranty", "require", strength="mandatory")
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        before = session.checkpoint(), choose.checkpoint()
        preview = {"member_clauses": ["broad"]}
        review = session.review_package_selection(choose, preview)
        grant, missing = review["mandatory"]
        self.assertEqual(grant["status"], "different_label")
        self.assertEqual(missing["status"], "no_linked_decision")
        self.assertIn("permit [broad] (included permission)", _format_package_selection(review))
        self.assertEqual(before, (session.checkpoint(), choose.checkpoint()))
        choose.revise("commercial_use", "conditional", strength="mandatory", conditions=["Trial only"])
        revised = session.review_package_selection(choose, preview)
        self.assertEqual(revised["mandatory"][0]["status"], "check_conditions")
        text = _format_package_selection(revised)
        self.assertNotIn("package proposes", text)
        self.assertIn("Trial only", text)
        self.assertIn("Check mandatory conditions for commercial_use against broad", text)
        self.assertIn("Your Choose request — Trial only", text)
        self.assertIn("commercial_use — requested conditional, proposed permit (included permission)", text)

    def test_mandatory_review_separates_missing_omitted_and_rendered_terms(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [], revision=REVISION)
        choose = SelectionSession(snapshot)
        choose.answer("warranty", "require", strength="mandatory")
        choose.answer("commercial_use", "prohibit", strength="mandatory")
        choose.answer("usage", "permit", strength="mandatory")
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        self.assertEqual(session.review_selection(choose)["mandatory_review"],
                         {"text_withheld": ["commercial_use", "usage", "warranty"]})
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        review = session.review_selection(choose)
        self.assertEqual(review["mandatory_review"], {"different_grant": ["commercial_use"],
                         "inspect_wording": ["usage"], "no_linked_wording": ["warranty"]})
        self.assertIn("No wording linked to the request — warranty", _format_selection_review(review))
        session.revise("category:warranty", "explicit_absence")
        self.assertEqual(session.review_selection(choose)["mandatory_review"],
                         {"text_withheld": ["commercial_use", "usage", "warranty"]})
        reviewed = clause("limited", "Synthetic grant without warranty terms.",
                          [("usage", "permit"), ("warranty", "explicit_absence")], order=80)
        required = clause("required", "Synthetic warranty provision.", [("warranty", "require")], order=81)
        session = GenerationSession(snapshot, library(extra_clauses=[reviewed, required]), allow_synthetic=True)
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "explicit_absence")
        updated = session.review_selection(choose)
        self.assertNotIn("opposing_omissions", review)
        self.assertEqual(updated["opposing_omissions"], [
            {"attribute_id": "warranty", "requested": "require", "draft_decision": "explicit_absence"}])
        self.assertIn("You required warranty, but the draft explicitly omits it.", _format_selection_review(updated))
        self.assertEqual(updated["mandatory_review"]["intentional_omission"], ["warranty"])
        self.assertEqual(updated["mandatory_review"]["no_linked_wording"], ["commercial_use"])
        choose.revise("warranty", "explicit_absence", strength="mandatory")
        self.assertNotIn("opposing_omissions", session.review_selection(choose))
        session.apply_revisions({"category:warranty": "specify", "warranty": "require"})
        reverse = session.review_selection(choose)
        self.assertIn("You asked to omit warranty, but the draft requires it.", _format_selection_review(reverse))
        choose.revise("warranty", "explicit_absence", strength="preference")
        self.assertNotIn("opposing_omissions", session.review_selection(choose))

    def test_choose_review_links_direct_and_inherent_decisions_to_one_rendered_unit(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [{"id": "a", "name": "A", "facts": {}}],
                                                   revision=REVISION)
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        choose = SelectionSession(snapshot)
        choose.answer("usage", "prohibit", strength="mandatory")
        choose.answer("commercial_use", "permit")
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        pending = session.review_selection(choose)
        self.assertIn("Intent only", _format_selection_review(pending))
        self.assertNotIn("decision_clauses", pending["decisions"][0])
        self.assertEqual(pending["draft_evidence"], [])
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        review = session.review_selection(choose)
        direct, indirect = review["decisions"]
        self.assertEqual(direct["decision_clauses"], ["broad"])
        self.assertNotIn("rendered_permission", direct)
        self.assertNotIn("decision_clauses", indirect)
        self.assertEqual(indirect["rendered_clauses"], ["broad"])
        unit, = review["draft_evidence"]
        comparison = session.compare_profile("a")
        self.assertEqual(comparison["draft_evidence"], [unit])
        self.assertEqual(comparison["decisions"][0]["rendered_clauses"], direct["decision_clauses"])
        text = _format_selection_review(review)
        self.assertIn("differs from your Choose answer", text)
        self.assertEqual(text.count("Wording in LICENSE — broad"), 2)
        self.assertEqual(text.count(unit["rendered_sha256"]), 1)
        self.assertNotIn(unit["rendered_text"], text)  # Full LICENSE accompanies the review.

    def test_choose_reminder_flags_a_rendered_grant_even_when_the_category_was_skipped(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [], revision=REVISION)
        session = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        choose = SelectionSession(snapshot)
        choose.answer("commercial_use", "prohibit", strength="mandatory")
        session.answer("category:usage", "specify")
        session.answer("usage", "permit")
        pending = session.review_selection(choose)
        self.assertFalse(pending["draft_evidence"])
        self.assertNotIn("rendered_permission", pending["decisions"][0])
        session.answer("category:commercial", "no_preference")
        session.answer("category:warranty", "no_preference")
        before = session.package()
        for state, comparison in (("prohibit", "different_label"), ("permit", "same_label"),
                                  ("conditional", "review_conditions")):
            choose.revise("commercial_use", state, conditions=["Below threshold"] if state == "conditional" else [])
            saved = choose.checkpoint()
            review = session.review_selection(choose)
            row, = review["decisions"]
            self.assertEqual(row["status"], "open")
            self.assertIsNone(row["draft_decision"])
            self.assertEqual(row["rendered_permission"], "permit")
            self.assertEqual(row["permission_review"], comparison)
            self.assertEqual(row["rendered_clauses"], ["broad"])
            unit, = review["draft_evidence"]
            self.assertEqual(unit["rendered_text"], before["LICENSE"].strip())
            text = _format_selection_review(review)
            self.assertIn("rendered grant", text)
            self.assertEqual("differs from your Choose request" in text, state == "prohibit")
            self.assertEqual("your requested conditions" in text, state == "conditional")
            self.assertEqual(choose.checkpoint(), saved)
            self.assertEqual(session.package(), before)

    def test_search_included_permission_only_after_rendering(self):
        from tools.licensing_cli import _format_draft_candidates
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "a", "name": "First", "facts": {"commercial_use": "permit", "usage": "permit"}},
            {"id": "b", "name": "Second", "facts": {"commercial_use": "prohibit", "usage": "permit"}},
            {"id": "c", "name": "Third", "facts": {"commercial_use": "unresolved"}},
        ], revision=REVISION)
        current = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        with self.assertRaisesRegex(GenerationError, "rendered permission"):
            current.find_terms(["commercial_use"])
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        before = current.package()
        suggestions = current.comparison_candidates()
        self.assertEqual(suggestions["attributes"], ["usage"])
        self.assertEqual([(r["id"], r["included_permission_labels"]) for r in suggestions["profiles"]],
                         [("a", {"commercial_use": "matching"}), ("b", {"commercial_use": "other_label"})])
        self.assertEqual(suggestions["additional_permissions"],
                         current.find_terms(["usage"])["additional_permissions"])
        display = _format_draft_candidates(suggestions, interactive=True)
        self.assertIn("terms commercial_use", display)
        self.assertIn("same permit label", display)
        self.assertIn("different label", display)
        self.assertIn("commercial use", display)
        self.assertIn("did not filter the default profile search", display)
        from tools.licensing_cli import _format_search_gaps
        gaps = current.comparison_gaps()
        self.assertEqual(gaps["additional_permissions"], suggestions["additional_permissions"])
        self.assertNotIn("commercial_use", gaps["label_counts"])
        self.assertIn("--find-terms commercial_use", _format_search_gaps(gaps))
        for labels in (["commercial_use"], ["usage", "commercial_use"], ["usage"]):
            result = current.find_terms(labels)
            searched = "commercial_use" in labels
            self.assertEqual([r["id"] for r in result["profiles"]], ["a"] if searched else ["a", "b"])
            effect, = result["additional_permissions"]
            self.assertEqual(effect, dict(attribute_id="commercial_use", rendered_permission="permit",
                                          effect_ids=["grant-effect:broad:commercial_use"], searched=searched))
            self.assertNotIn("commercial_use", result["outside_search"])
            text = _format_draft_candidates(result)
            self.assertIn("Included in search" if searched else "Outside search", text)
            self.assertIn("did not request it separately", text)
        self.assertEqual(before, current.package())
        current.revise("category:commercial", "specify")
        current.answer("commercial_use", "permit")
        self.assertNotIn("additional_permissions", current.find_terms(["commercial_use"]))
        self.assertNotIn("additional_permissions", current.comparison_candidates())
        self.assertNotIn("additional_permissions", current.comparison_gaps())

    def test_compare_rendered_permission_without_inventing_an_answer(self):
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "a", "name": "First", "facts": {"commercial_use": {
                "state": "prohibit", "applicability": {"material": "software"}}}},
            {"id": "b", "name": "Second", "facts": {}},
        ], revision=REVISION)
        current = GenerationSession(snapshot, self.example().library, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        self.assertEqual(current.compare_profile("a")["additional_permissions"], [])
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        before = current.package()
        for identifier, expected in (("a", "conflict"), ("b", "unknown")):
            report = current.compare_profile(identifier)
            self.assertEqual([r["attribute_id"] for r in report["decisions"]], ["usage"])
            effect, = report["additional_permissions"]
            self.assertEqual(effect["draft_scope_comparison"], expected)
            self.assertEqual(effect["rendered_permission"], "permit")
            self.assertNotIn("draft_decision", effect)
            self.assertEqual(effect["rendered_clauses"], ["broad"])
            self.assertEqual(effect["effect_ids"], [report["inherent_effects"][0]["id"]])
            focus = _focus_generation_profile(report, "commercial_use")
            self.assertEqual(focus["decisions"], [])
            self.assertEqual(_focus_generation_profile(report, "usage")["additional_permissions"], [])
            text = _format_generation_profile(focus)
            self.assertIn("did not request it separately", text)
            unit, = focus["draft_evidence"]
            self.assertIn("Draft wording from LICENSE", text)
            self.assertIn(unit["rendered_text"], text)
            self.assertNotIn("Draft wording from LICENSE", _format_generation_profile(report))
            self.assertIn(f"in draft scope [{expected}]", text)
            self.assertNotIn("Draft: permit", text)
            from tools.licensing_cli import _attach_generation_passages
            from types import SimpleNamespace
            _attach_generation_passages(SimpleNamespace(packaged={}), focus, identifier)
            excerpt, = focus["legal"]["draft"]["passages"]
            self.assertEqual(excerpt["text"].encode(),
                             before["LICENSE"].encode()[excerpt["start"]:excerpt["end"]])
            self.assertIn("legal effect unassessed", _format_generation_profile(focus))
            self.assertNotIn("legal", report)
        self.assertEqual(before, current.package())
        current.revise("category:commercial", "specify")
        current.answer("commercial_use", "permit")
        self.assertEqual(current.compare_profile("a")["additional_permissions"], [])

    def test_category_skip_keeps_effect_separate_from_user_choices(self):
        current = self.example()
        self.assertNotIn("wording_links", current.next_question())
        self.assertIsNone(current.package()["LICENSE"])
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        pkg = current.package()
        self.assertEqual(pkg["status"], "synthetic-test-only")
        self.assertIn("includes commercial use", pkg["summary.txt"])
        self.assertTrue(any(n.get("id") == "grant-effect:broad:commercial_use"
                            for n in pkg["review.json"]["risks"]))
        self.assertFalse(any(x["attribute"] == "commercial_use"
                             for x in pkg["license.json"]["decisions"]))
        current.revise("category:commercial", "explicit_absence")
        self.assertIsNone(current.package()["LICENSE"])

    def test_grant_conflict_warns_on_the_deciding_answer_and_clears_after_revision(self):
        def warnings(rows):
            return [row for row in rows if row["id"].startswith("grant-scope-conflict:")]

        for decision in ("prohibit", "conditional", "omit_category"):
            with self.subTest(decision=decision):
                current = self.example()
                if decision == "omit_category":
                    update = current.answer("category:commercial", "explicit_absence")
                    target = "category:commercial"
                else:
                    current.answer("category:commercial", "specify")
                    update = current.answer("commercial_use", decision)
                    target = "commercial_use"
                warning, = warnings(update["new_notifications"])
                self.assertEqual(warning["question_ids"], [target, "usage"])
                self.assertIn("includes commercial use", warning["message"])
                self.assertEqual(warning["qualification"], "procedural-uncertainty")
                self.assertEqual(warnings(current.package()["review.json"]["risks"]), [warning])
                later = current.answer("category:warranty", "no_preference")
                self.assertFalse(warnings(later["new_notifications"]))
                self.assertIsNone(current.package()["LICENSE"])
                current.revise("usage", "no_preference")
                self.assertFalse(warnings(current.analyze()["risks"]))
                again = current.revise("usage", "permit")
                self.assertEqual(warnings(again["new_notifications"]), [warning])

    def test_narrow_preference_never_overrides_a_conflict_or_parent(self):
        current = self.example()
        lib = current.library
        for parent, narrow in product((None, "permit", "prohibit", "no_preference"),
                                      (None, "permit", "prohibit", "conditional",
                                       "no_preference", "explicit_absence")):
            choices = {k: v for k, v in [("usage", parent), ("commercial_use", narrow)]
                       if v is not None}
            allowed = parent == "permit" and narrow in {"permit", "no_preference"}
            with self.subTest(choices=choices):
                self.assertEqual(lib.compose(choices)["text"] is not None, allowed)

    def test_confirmation_separates_inherent_effect_from_individual_answer(self):
        from tools.generated_schema import validate_generated_package
        from tools.licensing_cli import _show_generation_question
        from tools.records import ROOT
        rule = dict(id="authority", version="1.0.0", kind="require_attestation",
                    when=[dict(attribute="usage", decision="permit")],
                    message="Confirm title.", question_ids=["usage"], qualification=COMPOSITION)
        for answer in (None, "no_preference", "permit"):
            with self.subTest(answer=answer):
                current = self.example(rules=[rule])
                current.answer("category:warranty", "no_preference")
                current.answer("category:commercial", "specify" if answer else "no_preference")
                if answer:
                    current.answer("commercial_use", answer)
                    if answer == "permit":
                        current.answer("commercial_redistribution", "no_preference")
                question = current.next_question()
                self.assertEqual(question["kind"], "attestation")
                effect, = question["permission_effects"]
                self.assertEqual(effect["individual_answer"], answer)
                self.assertEqual(effect["attribute"], "commercial_use")
                self.assertEqual(effect["requires"], ["usage"])
                lines = []
                with patch("tools.licensing_cli._print_line", side_effect=lines.append):
                    _show_generation_question(question, current)
                self.assertIn("includes commercial use", " ".join(lines))
                if answer != "permit":
                    target = "commercial_use" if answer else "category:commercial"
                    self.assertIn("Revisit " + target, " ".join(lines))
                current.answer(question["id"], "confirm", basis_sha256=question["basis_sha256"])
                saved = current.state()
                preview = current.preview_revisions({"usage": "permit"})
                self.assertEqual(preview["cleared_declarations"], ["authority"])
                self.assertEqual(preview["next_question"]["kind"], "attestation")
                self.assertEqual(current.state(), saved)
                pkg = current.package()
                self.assertIn(effect, pkg["review.json"]["risks"])
                self.assertEqual("did not separately request" in pkg["summary.txt"], answer != "permit")
                spec = pkg["license.json"]
                self.assertEqual("commercial_use" in spec.get("no_preference_attributes", []),
                                 answer == "no_preference")
                self.assertEqual("commercial_use" in spec["relationships"]["grants"], answer == "permit")
                validate_generated_package(pkg, ROOT, library=current.library)
                if answer != "permit":
                    pkg["summary.txt"] = pkg["summary.txt"].replace(
                        "  You did not separately request this permission.\n", "")
                    with self.assertRaisesRegex(DataError, "inherent permission"):
                        validate_generated_package(pkg, ROOT, library=current.library)

    def test_incompatible_narrow_choice_explains_broad_grant_without_rewriting(self):
        for omitted in (False, True):
            with self.subTest(omitted=omitted):
                current = self.example()
                current.answer("category:commercial", "explicit_absence" if omitted else "specify")
                if not omitted:
                    current.answer("commercial_use", "prohibit")
                    current.answer("commercial_redistribution", "no_preference")
                current.answer("category:warranty", "no_preference")
                before = current.state()
                question = current.next_question()
                self.assertEqual(question["kind"], "unsupported")
                self.assertIn("The broad grant includes commercial use.", question["text"])
                self.assertEqual(question["question_ids"], sorted([
                    "usage", "category:commercial" if omitted else "commercial_use"]))
                self.assertIsNone(current.package()["LICENSE"])
                self.assertEqual(before, current.state())

    def test_preview_grant_revisions_preserves_original_even_when_later_change_fails(self):
        current = self.example()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("category:warranty", "no_preference")
        before = current.state()
        changes = {"commercial_use": "permit", "commercial_redistribution": "no_preference"}
        preview = current.preview_revisions(changes)
        self.assertEqual(current.state(), before)
        original = current.checkpoint()
        history = list(current.history)
        for invalid in ({}, {"attestation:authority": "confirm"},
                        {"commercial_use": "permit", "commercial_redistribution": "invalid"}):
            with self.assertRaises(GenerationError):
                current.preview_revisions(invalid)
            self.assertEqual(current.state(), before)
            with self.assertRaises(GenerationError):
                current.apply_revisions(invalid)
            self.assertEqual(current.state(), before)
            self.assertEqual(current.history, history)
            self.assertEqual(current.checkpoint(), original)
        update = current.apply_revisions(changes)
        self.assertEqual([r["question"] for r in current.history[len(history):]], list(changes))
        self.assertEqual(update["state"], current.state())
        self.assertEqual(preview["next_question"], current.next_question())
        self.assertEqual(preview["risks"], current.analyze()["risks"])

    def test_independent_unsupported_choices_survive_a_grant_conflict(self):
        current = self.example()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("commercial_redistribution", "permit")
        current.answer("category:warranty", "specify")
        current.answer("warranty", "require")
        question = current.next_question()
        self.assertEqual(question["question_ids"],
                         ["commercial_redistribution", "commercial_use", "usage", "warranty"])
        self.assertIn("broad grant includes commercial use", question["text"])
        self.assertIsNone(current.package()["LICENSE"])

    def test_narrower_wording_prevents_a_universal_grant_warning(self):
        alternative = clause("limited", "Recipients may run this for private use.",
                             [("usage", "permit")])
        model = self.example(alternative).library
        choices = {"usage": "permit", "commercial_use": "prohibit"}
        self.assertEqual(model.conflicting_grants(
            [{"attribute": "usage", "decision": "permit"}], choices, {}), ([], set()))
        self.assertEqual(model.pending_grant_conflicts(choices, {}), [])

    def test_individual_skip_requires_visible_effect_and_complete_review(self):
        from tools.generated_schema import validate_generated_package
        from tools.records import ROOT
        current = self.example()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "no_preference")
        current.answer("category:warranty", "no_preference")
        pkg = current.package()
        self.assertEqual(pkg["status"], "synthetic-test-only")
        self.assertEqual(current.state()["answers"]["commercial_use"]["decision"], "no_preference")
        self.assertFalse(any(x["attribute"] == "commercial_use"
                             for x in pkg["license.json"]["decisions"]))
        pkg["review.json"]["risks"] = []
        with self.assertRaisesRegex(DataError, "inherent permission"):
            validate_generated_package(pkg, ROOT, library=current.library)

class GenerationCoverageTests(unittest.TestCase):
    def test_ip_navigation_keeps_matches_out_of_decisions_and_legal_passages(self):
        from tools.generation_engine import _draft_wording_locations
        from tools.licensing_cli import _draft_notice_lines, _focus_generation_profile
        text = "Café ☕\nUnpatented material and bookmarks.\nPATENTS and trade marks.\nNames or marks for promotion."
        raw = text.encode()
        unit = dict(id="grant", version=1, rendered_text=text, license_utf8_range=dict(start=0, end=len(raw)))
        view = {"decisions": [], "other_edition_observations": []}
        for key, count in (("patent_grant", 1), ("trademark_use", 2), ("promotional_name_use", 1)):
            self.assertFalse(_draft_wording_locations([unit], {"grant": {"variables": ["OWNER"]}}, key))
            matches = _draft_wording_locations([unit], {"grant": {"variables": []}}, key)
            self.assertEqual(len(matches), count)
            for match in matches:
                data = raw[match["start"]:match["end"]]
                self.assertEqual(data.decode(), match["text"])
                self.assertEqual(sha256(data).hexdigest(), match["sha256"])
            view["other_edition_observations"].append(dict(
                attribute_id=key, comparison="unassessed_draft_effect", facts=[], draft_wording_matches=matches))
        overview = " ".join(_draft_notice_lines(view))
        for row in view["other_edition_observations"]:
            key = row["attribute_id"]
            self.assertIn("--compare-attribute " + key, overview)
            focused = _focus_generation_profile(view, key)
            self.assertFalse(focused["decisions"])
            self.assertNotIn("rendered_clauses", focused["other_edition_observations"][0])
            self.assertIn("text matches only", _draft_notice_lines(focused)[0])
        self.assertNotIn("PATENTS", overview)

    def test_changed_file_locations_are_literal_not_decisions(self):
        from tools.generation_engine import _draft_wording_locations
        from tools.licensing_cli import _draft_notice_lines, _focus_generation_profile

        text = "Café\nA changed-file notice.\nOther text.\nNotice identifying that file as changed.\x1b"
        raw = b"prefix\n" + text.encode()
        unit = dict(id="unit", version=1, rendered_text=text,
                    license_utf8_range=dict(start=7, end=len(raw)))
        self.assertFalse(_draft_wording_locations([unit], {"unit": {"variables": ["NAME"]}}, "mark_changes"))
        matches = _draft_wording_locations([unit], {"unit": {"variables": []}}, "mark_changes")
        self.assertEqual(len(matches), 2)
        for match in matches:
            data = raw[match["start"]:match["end"]]
            self.assertEqual(data.decode(), match["text"])
            self.assertEqual(sha256(data).hexdigest(), match["sha256"])
        row = dict(attribute_id="mark_changes", comparison="unassessed_draft_effect",
                   facts=[], draft_wording_matches=matches)
        for bucket in ("other_edition_terms", "other_edition_observations"):
            view = {"decisions": [], bucket: [row]}
            self.assertIn("--compare-attribute mark_changes", _draft_notice_lines(view)[0])
            focus = _focus_generation_profile(view, "mark_changes")
            self.assertFalse(focus["decisions"])
            self.assertEqual(focus[bucket][0]["comparison"], "unassessed_draft_effect")
            lines = "\n".join(_draft_notice_lines(focus))
            self.assertIn("text matches only", lines)
            self.assertIn("\\u001b", lines)
            self.assertNotIn("\x1b", lines)
        self.assertEqual(_draft_notice_lines({"decisions": []}), [])

    def test_existing_conditional_term_is_an_alternative_only_for_matching_direction(self):
        definition = AttributeDefinition("usage", "usage", "Use the paper?", 1,
                                         ("permit", "conditional", "prohibit", "no_preference"))
        for predicate in ("permission", "restriction"):
            snapshot = KnowledgeSnapshot.from_fixture((definition,), [{
                "id": "one", "name": "One", "facts": {"usage": {
                    "state": "conditional", "conditions": ["Keep the notice."],
                    "applicability": {"material": "paper"},
                    "projection": {"source_predicate": predicate}}}}], revision=REVISION)
            current = GenerationSession(snapshot, library(), allow_synthetic=True)
            current.answer("category:usage", "specify")
            current.answer("usage", "permit")
            before = current.checkpoint()
            row, = current.compare_profile("one")["decisions"]
            self.assertEqual(row["draft_scope_comparison"], "unknown")
            self.assertEqual(row["edition_conditional_terms"], [
                {"claim": None, "direction": "grant", "conditions": ["Keep the notice."],
                 "context": {"material": "paper"}}] if predicate == "permission" else [])
            self.assertEqual(before, current.checkpoint())

    def test_reference_rendered_permission_incomplete_intent_and_overlapping_labels(self):
        definition = AttributeDefinition("usage", "usage", "Use the paper?", 1,
                                         ("permit", "conditional", "prohibit", "no_preference"))
        def compare(state, statement, decision, *, activity=None):
            context = {"material": "paper"}
            scope = dict(context)
            if activity:
                context["activity"] = "research"
                scope["activity"] = activity
            snapshot = KnowledgeSnapshot.from_fixture((definition,), [{
                "id": "R", "name": "Red", "facts": {"usage": {
                    "state": state, "statement": statement, "applicability": scope}}}], revision=REVISION)
            wording = "You may use the paper for research." if activity else "You may use the paper."
            catalog = ClauseLibrary({
                "schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [{**clause("paper-grant", wording, [("usage", "permit")]),
                             "applicability": context}],
                "rules": [], "equivalences": []}, selected_claims=SELECTED, synthetic=True)
            current = GenerationSession(snapshot, catalog, context=context, allow_synthetic=True)
            current.answer("category:usage", "specify")
            current.answer("usage", decision)
            report = current.compare_profile("R")
            row, = report["decisions"]
            if decision == state == "permit":
                from tools.licensing_cli import _format_draft_candidates
                for matches in (current.comparison_candidates(), current.find_terms(["usage"])):
                    candidate, = matches["profiles"]
                    self.assertEqual(candidate["id"], "R")
                    self.assertEqual(candidate.get("unmatched_draft_dimensions", {}).get("usage", []),
                                     row["unmatched_draft_dimensions"])
                    self.assertEqual("Draft scope unconfirmed for activity (usage)" in
                                     _format_draft_candidates(matches), bool(activity))
            self.assertIn("does not establish", report["effect_limit"])
            self.assertEqual(row["facts"][0]["statement"], statement)
            if decision == "permit":
                self.assertEqual(current.package()["LICENSE"].strip(), wording)
                self.assertEqual(row["rendered_clauses"], ["paper-grant"])
            else:
                self.assertIsNone(current.package()["LICENSE"])
                self.assertEqual(report["comparison_basis"], "intent_only")
                self.assertFalse(row["rendered_clauses"])
            return row

        denial = "You may not use the paper."
        self.assertEqual(compare("prohibit", denial, "permit")["draft_scope_comparison"], "conflict")
        incomplete = compare("prohibit", denial, "conditional")
        self.assertNotEqual(incomplete["draft_scope_comparison"], "supported")
        overlap = compare("permit", "You may use the paper for teaching.", "permit", activity="teaching")
        self.assertEqual(overlap["draft_scope_comparison"], "unknown")
        self.assertEqual(overlap["unmatched_draft_dimensions"], ["activity"])
        preview, = overlap["edition_scope_previews"]
        self.assertEqual(preview["details"], {"material": "paper", "activity": "teaching"})
        self.assertEqual(preview["outcome"], "supported")
        self.assertFalse(preview["remaining_terms"])

    def test_compare_revisions_matches_a_separate_edit_and_preserves_the_draft(self):
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "prohibit"}}
        ], revision=REVISION)
        current = GenerationSession(snapshot, library(), allow_synthetic=True)
        before = current.checkpoint(), current.revision, current.package()
        changes = {"category:usage": "specify", "usage": "permit"}
        comparison = current.compare_revisions(changes, "one")
        self.assertTrue(comparison.pop("hypothetical"))
        self.assertEqual(comparison["comparison_basis"], "intent_only")
        self.assertEqual(len(comparison["decisions"]), 1)
        edited = GenerationSession(snapshot, library(), allow_synthetic=True)
        edited.apply_revisions(changes)
        self.assertEqual(comparison, edited.compare_profile("one"))
        with self.assertRaises(DataError):
            current.compare_revisions(changes, "unknown")
        self.assertEqual((current.checkpoint(), current.revision, current.package()), before)

    def test_edition_preview_evaluates_competing_findings_without_revising_draft(self):
        scope = {"activity": "teaching"}
        for second, expected in (("prohibit", "unknown"), ("unresolved", "unknown"),
                                 ("permit", "conditional")):
            snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
                {"id": "one", "name": "One", "facts": {"usage": [
                    {"state": "permit", "applicability": scope, "conditions": ["Keep notice."]},
                    {"state": second, "applicability": scope,
                     "conditions": ["Include instructions."] if second == "permit" else []}]}}
            ], revision=REVISION)
            current = GenerationSession(snapshot, library(), allow_synthetic=True)
            current.answer("category:usage", "specify")
            current.answer("usage", "permit")
            before = current.checkpoint()
            row, = current.compare_profile("one")["decisions"]
            self.assertEqual(row["draft_scope_comparison"], "unknown")
            option, = row["edition_scope_previews"]
            self.assertEqual(option["outcome"], expected)
            self.assertEqual(option["details"], scope)
            if second == "permit":
                self.assertEqual([t["conditions"] for t in option["remaining_terms"]],
                                 [["Keep notice."], ["Include instructions."]])
            self.assertEqual(current.checkpoint(), before)

    def test_draft_and_general_review_warnings_have_separate_scope(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        candidates = []
        for state in ("conditional", "prohibit", "not_addressed"):
            fact = AttributeFact(state, conditions=("For evaluation.",),
                                 applicability={"material": "software"},
                                 projection={"source_predicate": "restriction"},
                                 claim={"kind": "claim", "id": "finding", "revision": 1})
            candidates.append(LicenseCandidate(state, state, "1", (), {"usage": (fact,)}))
        snap = KnowledgeSnapshot(REVISION, definitions(), tuple(candidates), "synthetic")
        current = GenerationSession(snap, library(), allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        for material in ("manual", "software"):
            current.revise_context({"material": material})
            for key, flag, expected in (("conditional", "grant_evidence_gap", "restriction_only"),
                                        ("prohibit", "possible_conflict", True)):
                row, = current.compare_profile(key)["decisions"]
                self.assertEqual(row[flag], expected)
                if material == "manual":
                    self.assertEqual(row["draft_scope_comparison"], "unknown")
                    self.assertNotIn("draft_scope_" + flag, row)
                else:
                    self.assertEqual(row["draft_scope_" + flag], expected)
            if material == "manual":
                view = current.compare_profile("not_addressed")
                row, = view["decisions"]
                self.assertEqual(row["comparison"], "unknown")
                self.assertEqual(row["draft_scope_comparison"], "unknown")
                self.assertNotIn("possible_conflict", row)
                self.assertNotIn("grant_evidence_gap", row)
                text = _format_generation_profile(_focus_generation_profile(view, "usage"))
                self.assertIn("bounded omission", text)
                self.assertIn("Different labels may overlap", text)

    def test_comparison_rechecks_exact_draft_scope_on_revision(self):
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {
                "usage": {"state": "permit", "applicability": {"material": "software"}}}},
        ], revision=REVISION)
        current = GenerationSession(snapshot, library(), allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        for context, expected in (({"material": "software"}, "supported"),
                                  ({"material": "documentation"}, "unknown"),
                                  ({"material": "software", "jurisdiction": "AU"}, "unknown"),
                                  ({}, "conditional")):
            current.revise_context(context)
            row, = current.compare_profile("one")["decisions"]
            self.assertEqual(row["comparison"], "conditional")
            self.assertEqual(row["draft_scope_comparison"], expected)
            self.assertEqual(row["unmatched_draft_dimensions"],
                             (["jurisdiction"] if "jurisdiction" in context else ["material"])
                             if expected == "unknown" else [])

    def test_existing_terms_outside_draft_choices_never_become_omissions_or_answers(self):
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {
                "usage": "permit", "commercial_use": "not_addressed", "warranty": [
                    {"state": "require", "statement": "Use this notice.", "conditions": ["If shared."]},
                    {"state": "unresolved", "statement": "Other circumstances remain open."}]}}
        ], revision=REVISION)
        current = GenerationSession(snapshot, library(), allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        self.assertFalse(current.compare_profile("one")["other_edition_terms"])
        self.assertFalse(current.compare_profile("one")["other_edition_observations"])
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        before = current.package()
        report = current.compare_profile("one")
        other, = report["other_edition_terms"]
        self.assertEqual(other["attribute_id"], "warranty")
        self.assertEqual(other["comparison"], "unassessed_draft_effect")
        self.assertNotIn("draft_decision", other)
        self.assertEqual(len(other["facts"]), 2)
        self.assertIn("--compare-attribute ID: warranty", _format_generation_profile(report))
        focus = _focus_generation_profile(report, "warranty")
        self.assertFalse(focus["decisions"] or focus["additional_permissions"])
        text = _format_generation_profile(focus)
        for expected in ("unassessed", "If shared.", "Use this notice.", "Other circumstances remain open."):
            self.assertIn(expected, text)
        self.assertNotIn("Draft wording from LICENSE", text)
        self.assertFalse(_focus_generation_profile(report, "usage")["other_edition_terms"])
        observations = {r["attribute_id"]: r for r in report["other_edition_observations"]}
        observation = observations["commercial_use"]
        self.assertEqual(observations["commercial_redistribution"]["facts"], [])
        gap = _focus_generation_profile(report, "commercial_redistribution")
        self.assertIn("No recorded finding", _format_generation_profile(gap))
        self.assertEqual(observation["comparison"], "unassessed_draft_effect")
        self.assertNotIn("draft_decision", observation)
        focus = _focus_generation_profile(report, "commercial_use")
        self.assertFalse(focus["decisions"] or focus["additional_permissions"] or focus["other_edition_terms"])
        text = _format_generation_profile(focus)
        self.assertIn("not_addressed", text)
        self.assertIn("unassessed", text)
        self.assertNotIn("Draft wording from LICENSE", text)
        with self.assertRaises(DataError):
            _focus_generation_profile(report, "unknown_attribute")
        self.assertEqual(before, current.package())

    def test_focused_permission_keeps_limits_in_the_same_rendered_grant(self):
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        rule = dict(id="business", version="1.0.0", kind="require_attestation",
                    when=[dict(attribute="commercial_use", decision="prohibit")],
                    message="Exclude paid work?", question_ids=["commercial_use"],
                    qualification=COMPOSITION)
        grant = clause("combined", "Run this software only for noncommercial purposes.",
                       [("usage", "permit"), ("commercial_use", "prohibit")])
        model = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                               "clauses": [grant], "rules": [rule], "equivalences": []},
                              selected_claims=SELECTED, synthetic=True)
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}}], revision=REVISION)
        current = GenerationSession(snapshot, model, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("commercial_redistribution", "no_preference")
        current.answer("category:warranty", "no_preference")
        pending = _focus_generation_profile(current.compare_profile("one"), "usage")
        self.assertNotIn("same_clause_limits", pending)
        q = current.next_question()
        current.answer(q["id"], "confirm", basis_sha256=q["basis_sha256"])
        report = current.compare_profile("one")
        focused = _focus_generation_profile(report, "usage")
        self.assertEqual(focused["same_clause_limits"], [
            {"attribute_id": "commercial_use", "draft_decision": "prohibit", "rendered_clauses": ["combined"]}])
        self.assertEqual(focused["same_clause_confirmations"], report["draft_confirmations"])
        self.assertEqual(focused["draft_confirmations"], [])
        text = _format_generation_profile(focused)
        self.assertIn("Commercial use is prohibited in your draft choices", text)
        self.assertEqual(text.count(rule["message"]), 1)
        self.assertNotIn("same_clause_limits", _focus_generation_profile(report, "commercial_use"))
        self.assertNotIn("same_clause_limits", report)

    def test_compare_keeps_confirmed_terms_separate_from_edition_evidence(self):
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        rule = dict(id="authority", version="1.0.0", kind="require_attestation",
                    when=[dict(attribute="usage", decision="permit")],
                    message="Confirm authority for the listed files.", question_ids=["usage"],
                    qualification=COMPOSITION)
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}}], revision=REVISION)
        current = GenerationSession(snapshot, library(rules=[rule]), allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional", parameters={"threshold": 350})
        current.answer("commercial_redistribution", "no_preference")
        current.answer("category:warranty", "no_preference")
        question = current.next_question()
        self.assertFalse(current.compare_profile("one")["draft_confirmations"])
        self.assertEqual(question["applied_variables"], {"COMMERCIAL_USE_THRESHOLD": "350"})
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        choose = SelectionSession(snapshot)
        choose.answer("usage", "permit", strength="mandatory")
        choose.answer("commercial_use", "permit", strength="mandatory")
        self.assertEqual(current.review_selection(choose)["draft_confirmations"], [])
        current.answer(question["id"], "confirm", basis_sha256=question["basis_sha256"])
        report = current.compare_profile("one")
        review = current.review_selection(choose)
        self.assertEqual(review["draft_confirmations"], report["draft_confirmations"])
        self.assertEqual(review["mandatory_review"]["check_decision_conditions"], ["commercial_use"])
        text = _format_selection_review(review)
        self.assertEqual(text.count(rule["message"]), 1)
        self.assertIn("triggers, scope and exceptions", text)
        self.assertIn("350", text)
        self.assertNotIn("draft decision differs", text)
        confirmation, = report["draft_confirmations"]
        self.assertEqual(question["applied_variables"], current.package()["provenance.json"]["applied_variables"])
        self.assertEqual(confirmation["qualification"], COMPOSITION)
        self.assertEqual(confirmation["basis_sha256"], question["basis_sha256"])
        focused = _focus_generation_profile(report, "usage")
        self.assertIn(rule["message"], _format_generation_profile(focused))
        other = _focus_generation_profile(report, "commercial_use")
        self.assertFalse(other["draft_confirmations"])
        self.assertNotIn(rule["message"], _format_generation_profile(other))
        package = current.package()
        package["license.json"]["attestations"][0]["basis_sha256"] = "0" * 64
        with self.assertRaisesRegex(GenerationError, "draft confirmation"):
            current._review_selection(choose, package)
        with self.assertRaisesRegex(GenerationError, "draft confirmation"):
            current._compare_package("one", package)
        package["license.json"]["attestations"].clear()
        with self.assertRaisesRegex(GenerationError, "draft confirmations"):
            current._compare_package("one", package)

    def test_comparison_ranges_use_exact_utf8_with_internal_paragraphs_and_substitutions(self):
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        first = "Café.\n\nUse the sample."
        records = [clause("usage-grant", first, [("usage", "permit")]),
                   clause("commercial-threshold", "Below {{COMMERCIAL_USE_THRESHOLD}} units.",
                          [("commercial_use", "conditional")], order=20)]
        clauses = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                                 "clauses": records, "rules": [], "equivalences": []},
                                selected_claims=SELECTED, synthetic=True)
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}}], revision=REVISION)
        current = GenerationSession(snapshot, clauses, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional", parameters={"threshold": 350})
        current.answer("commercial_redistribution", "no_preference")
        current.answer("category:warranty", "no_preference")
        package = current.package()
        draft = current.compare_profile("one")
        raw = package["LICENSE"].encode("utf-8")
        a, b = draft["draft_evidence"]
        self.assertEqual(a["rendered_text"], first)
        self.assertEqual(b["rendered_text"], "Below 350 units.")
        self.assertEqual(b["license_utf8_range"]["start"], len(first.encode("utf-8")) + 2)
        for unit in (a, b):
            span = unit["license_utf8_range"]
            data = raw[span["start"]:span["end"]]
            self.assertEqual(sha256(data).hexdigest(), unit["rendered_sha256"])
            self.assertEqual(data.decode("utf-8"), unit["rendered_text"])
        text = _format_generation_profile(_focus_generation_profile(draft, "commercial_use"))
        self.assertIn("Below 350 units.", text)
        self.assertNotIn("Café", text)
        package["provenance.json"]["clauses"][1]["rendered_sha256"] = "0" * 64
        with self.assertRaisesRegex(GenerationError, "draft evidence"):
            current._compare_package("one", package)

    def test_comparison_refuses_revision_while_reading_draft(self):
        from tools.selection_engine import SelectionSession

        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}},
        ], revision=REVISION)
        for rendered, operation in product((False, True), (
                "compare_profile", "comparison_candidates", "comparison_gaps",
                "find_terms", "review_selection")):
            with self.subTest(rendered=rendered, operation=operation):
                draft = GenerationSession(snapshot, library(), allow_synthetic=True)
                draft.answer("category:usage", "specify")
                draft.answer("usage", "permit")
                if rendered:
                    draft.answer("category:commercial", "no_preference")
                    draft.answer("category:warranty", "no_preference")
                selection = SelectionSession(snapshot)
                selection.answer("usage", "permit", strength="mandatory")
                args = {"compare_profile": ("one",), "find_terms": (["usage"],),
                        "review_selection": (selection,)}
                package = draft.package

                def revise_after_render():
                    view = package()
                    self.assertEqual(view["LICENSE"] is not None, rendered)
                    draft.revise("usage", "prohibit")
                    return view

                with (patch.object(draft, "package", side_effect=revise_after_render),
                      self.assertRaisesRegex(GenerationError, "draft changed during comparison")):
                    getattr(draft, operation)(*args.get(operation, ()))
                latest = draft.compare_profile("one")
                self.assertEqual(latest["decisions"][0]["draft_decision"], "prohibit")

    def test_comparisons_follow_revisions_and_require_a_snapshot(self):
        with self.assertRaisesRegex(GenerationError, "knowledge snapshot"):
            session().comparison_candidates()
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}},
            {"id": "two", "name": "Two", "facts": {"usage": "prohibit"}},
        ], revision=REVISION)
        current = GenerationSession(snapshot, library(), allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        before = current.state()
        self.assertEqual(current.comparison_candidates()["profiles"][0]["id"], "one")
        report = current.compare_profile("two")
        self.assertEqual(report["decisions"][0]["facts"][0]["state"], "prohibit")
        self.assertEqual(report["comparison_basis"], "intent_only")
        self.assertEqual(report["draft_evidence"], [])
        self.assertEqual(report["decisions"][0]["comparison"], "conflict")
        self.assertEqual(report["decisions"][0]["rendered_clauses"], [])
        self.assertEqual(current.state(), before)
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        draft = current.compare_profile("one")
        self.assertEqual(draft["comparison_basis"], "rendered_specification")
        unit, = draft["draft_evidence"]
        raw = current.package()["LICENSE"].encode("utf-8")
        self.assertEqual(unit["license_utf8_range"], {"start": 0, "end": len(raw) - 1})
        self.assertEqual(unit["rendered_text"].encode("utf-8"), raw[:-1])
        self.assertEqual(unit["rendered_sha256"], sha256(current.package()["LICENSE"].rstrip().encode()).hexdigest())
        self.assertEqual(unit["qualifications"]["meaning"], MEANING)
        self.assertIn("legal effect", draft["effect_limit"])
        self.assertEqual(draft["decisions"][0]["comparison"], "supported")
        self.assertEqual(draft["decisions"][0]["rendered_clauses"], ["usage-grant"])
        current.revise("usage", "prohibit")
        self.assertEqual(current.comparison_candidates()["profiles"][0]["id"], "two")
        self.assertEqual(current.compare_profile("one")["decisions"][0]["draft_decision"], "prohibit")
        current.remove("usage")
        self.assertIsNone(current.comparison_candidates())
        self.assertEqual(current.compare_profile("one")["decisions"], [])

    def test_counts_cells_once_and_keeps_ambiguous_findings_out_of_gaps(self):
        from tools.generation_coverage import measure
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": "a", "name": "A", "facts": {
                "usage": {"state": "permit", "conditions": ["credit"]},
                "commercial_use": "prohibit", "warranty": "not_addressed"}},
            {"id": "b", "name": "B", "facts": {
                "usage": [{"state": "permit"}, {"state": "prohibit"}],
                "commercial_use": "unresolved", "warranty": "explicit_absence"}},
        ], revision=REVISION)
        report = measure(snapshot, library(), {"material": "software"})
        self.assertEqual(report["cell_counts"], {
            "label_only": 1, "no_expression": 2, "multiple_findings": 1,
            "not_addressed": 1, "unresolved": 1, "missing": 2})
        self.assertEqual({row["attribute"] for row in report["gaps"]}, {"commercial_use", "warranty"})
        self.assertTrue(report["profiles"][0]["cells"]["usage"]["findings"][0]["conditional"])
        self.assertEqual(len(report["profiles"][1]["cells"]["usage"]["findings"]), 2)
        self.assertEqual(measure(snapshot, library(), {"jurisdiction": "AU"})["available_expressions"], [])
        with self.assertRaisesRegex(GenerationError, "revisions differ"):
            measure(KnowledgeSnapshot.from_fixture(definitions(), [], revision="other"),
                    library(), {"material": "software"})


class OmissionCoverageTests(unittest.TestCase):
    def test_omission_requires_current_wording_in_the_requested_scope(self):
        reviewed = clause("limited", "Synthetic grant without warranty terms.",
                          [("usage", "permit"), ("warranty", "explicit_absence")], order=80)
        catalog = library(extra_clauses=[reviewed])
        for context, current in (({"jurisdiction": "AU"}, True), ({}, False), ({}, True)):
            with self.subTest(context=context, current=current), patch.object(
                    ClauseLibrary, "_reuse_current", return_value=current):
                s = GenerationSession(definitions(), catalog, context=context,
                                      knowledge_revision=REVISION, allow_synthetic=True)
                update = s.answer("category:warranty", "explicit_absence")
                warnings = [item for item in update["new_notifications"]
                            if item["id"] == "unverified-omission-category-warranty"]
                self.assertEqual(len(warnings), int(bool(context) or not current))
                if warnings:
                    self.assertIn("in this scope", warnings[0]["message"])
                    self.assertIn("omission of warranty.", warnings[0]["message"])
                    self.assertNotIn(warnings[0], s.revise(
                        "category:warranty", "explicit_absence")["new_notifications"])

    def test_category_warning_identifies_only_missing_omissions(self):
        reviewed = clause("limited", "Synthetic grant without commercial use terms.",
                          [("usage", "permit"), ("commercial_use", "explicit_absence")], order=80)
        s = session(extra_clauses=[reviewed])
        update = s.answer("category:commercial", "explicit_absence")
        warning, = [item for item in update["new_notifications"]
                    if item["id"] == "unverified-omission-category-commercial"]
        self.assertIn("commercial_redistribution", warning["message"])
        self.assertNotIn("commercial_use", warning["message"])

    def test_unverified_omission_does_not_silently_become_a_skip(self):
        for question in ("warranty", "category:warranty"):
            with self.subTest(question=question):
                current = session()
                current.answer("category:usage", "specify")
                current.answer("usage", "permit")
                current.answer("category:commercial", "no_preference")
                if question == "warranty":
                    current.answer("category:warranty", "specify")
                update = current.answer(question, "explicit_absence")
                warning = [row for row in update["new_notifications"]
                           if row["id"].startswith("unverified-omission-")]
                self.assertEqual(len(warning), 1)
                self.assertIn("warranty", warning[0]["message"])
                repeat = current.revise(question, "explicit_absence")
                self.assertNotIn(warning[0], repeat["new_notifications"])
                from tools.licensing_cli import _show_generation_question
                with patch("tools.licensing_cli._print_line") as show:
                    _show_generation_question(current.next_question(), current)
                    self.assertTrue(any("revise " + question in call.args[0]
                                        for call in show.call_args_list))
                self.assertEqual(current.next_question()["question_ids"], [question])
                package = current.package()
                self.assertEqual(package["status"], "unsupported")
                self.assertIsNone(package["LICENSE"])
                reason = package["review.json"]["unsupported_provisions"][0]
                self.assertEqual(reason["attribute"], "warranty")
                self.assertEqual(reason["decision"], "explicit_absence")
                current.revise(question, "no_preference")
                self.assertNotIn(warning[0], current.analyze()["risks"])
                self.assertEqual(current.package()["status"], "synthetic-test-only")

    def test_verified_omission_selects_matching_wording_and_needs_a_grant(self):
        reviewed = clause("limited", "Synthetic grant without warranty terms.",
                          [("usage", "permit"), ("warranty", "explicit_absence")], order=80)
        current = session(extra_clauses=[reviewed])
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "explicit_absence")
        current.answer("category:usage", "no_preference")
        self.assertIsNone(current.package()["LICENSE"])
        current.revise("category:usage", "specify")
        current.answer("usage", "permit")
        self.assertIn("Synthetic grant", current.package()["LICENSE"])


class WordingGuidanceTests(unittest.TestCase):
    def test_category_inventory_guides_without_filtering_or_selecting_intent(self):
        from tools.licensing_cli import _generation_wording_hint
        current = session()
        category = current.next_question()
        self.assertEqual(category["wording_options"], {
            "commercial_use": ["conditional"], "commercial_redistribution": []})
        self.assertIn("Only some", _generation_wording_hint(category, current))
        detail = current.answer("category:commercial", "specify")["next_question"]
        self.assertEqual(detail["wording_options"], {"commercial_use": ["conditional"]})
        self.assertIn("permit", detail["options"])
        self.assertEqual(current.answers, {})
        current.revise_context({"material": "software", "jurisdiction": "AU"})
        self.assertEqual(current.next_question()["wording_options"], {"commercial_use": []})
        current.remove("category:commercial")
        revised = current.next_question()
        self.assertEqual(revised["wording_options"], {
            "commercial_use": [], "commercial_redistribution": []})
        self.assertIn("No clause", _generation_wording_hint(revised, current))
        self.assertEqual(revised["options"], category["options"])

    def test_scope_hint_keeps_all_choices_and_does_not_claim_completeness(self):
        from tools.licensing_cli import _generation_wording_hint
        s = session()
        q = s._question(s.by_id["usage"])
        before = s.specification()
        hint = _generation_wording_hint(q, s)
        self.assertIn("Permit running the software", hint)
        self.assertIn("must also fit", hint)
        self.assertNotIn("prohibit", hint)
        self.assertIn("prohibit", q["options"])
        self.assertEqual(s.specification(), before)
        self.assertIsNone(_generation_wording_hint({"kind": "category"}, s))

    def test_scope_hint_excludes_unassessed_dimensions_and_expired_reuse(self):
        from tools.licensing_cli import _generation_wording_hint
        from unittest.mock import patch
        s = session()
        q = s._question(s.by_id["usage"])
        with patch.object(ClauseLibrary, "_reuse_current", return_value=False):
            self.assertIn("No clause", _generation_wording_hint(q, s))
        scoped = GenerationSession(definitions(), library(), context={"jurisdiction": "AU"},
                                   knowledge_revision=REVISION, allow_synthetic=True)
        self.assertIn("No clause", _generation_wording_hint(q, scoped))


class QuestionnaireTests(unittest.TestCase):

    def test_package_preview_reserves_only_the_pending_conditional_slot(self):
        rule = {"id": "limited-package", "version": "1.0.0", "kind": "package_profile",
                "when": [], "member_clause_ids": ["use", "limit"],
                "message": "Test a scoped grant.", "question_ids": ["usage", "commercial_use"],
                "qualification": COMPOSITION}
        base = clause("use", "Synthetic use.", [("usage", "permit")], order=1)
        question = AttributeDefinition(id="commercial_use", category="commercial", complexity=1,
                                       question="Commercial use?", options=("conditional", "no_preference"))
        for field, definition, expected in (
                ("CONDITION", question, "condition:commercial_use"),
                ("THRESHOLD", definitions()[1], "parameter:commercial_use:threshold"),
                ("THRESHOLD", question, None)):
            with self.subTest(field=field, expected=expected):
                name = "COMMERCIAL_USE_" + field
                limit = clause("limit", "Test {{" + name + "}}.",
                               [("commercial_use", "conditional")])
                limit["variables"] = [name]
                lib = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                                     "clauses": [base, limit], "rules": [rule], "equivalences": []},
                                    selected_claims=SELECTED, synthetic=True)
                draft = GenerationSession((definitions()[0], definition), lib,
                                          knowledge_revision=REVISION, allow_synthetic=True)
                before = draft.checkpoint()
                if expected is None:
                    with self.assertRaisesRegex(GenerationError, "exact package sequence"):
                        draft.preview_package_decisions(rule["id"])
                    self.assertEqual(before, draft.checkpoint())
                    continue
                preview = draft.preview_package_decisions(rule["id"])
                self.assertEqual(before, draft.checkpoint())
                draft.apply_revisions(preview["changes"])
                self.assertEqual(draft.next_question()["id"], expected)
                self.assertFalse(draft.package()["LICENSE"])

    def test_exact_condition_choices_survive_a_rejected_free_text_answer(self):
        name = "COMMERCIAL_USE_CONDITION"
        row = clause("limited-use", "Test use for {{COMMERCIAL_USE_CONDITION}}.",
                     [("commercial_use", "conditional")])
        row["variables"] = [name]
        row["expresses"][0]["direction"] = "grant"
        row["variable_contracts"] = {name: {"kind": "enum", "values": ["institutional research"]}}
        other = {**row, "id": "out-of-scope", "applicability": {"activity": "elsewhere"},
                 "synthetic_entity": {**row["synthetic_entity"], "id": "synthetic-out-of-scope",
                                      "clause_key": "out-of-scope"},
                 "variable_contracts": {name: {"kind": "enum", "values": ["outside scope"]}}}
        lib = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                             "clauses": [row, other], "rules": [], "equivalences": []},
                            selected_claims=SELECTED, synthetic=True)
        item = AttributeDefinition(id="commercial_use", category="commercial", complexity=1,
                                   question="Commercial use?", options=("permit", "conditional", "no_preference"))
        draft = GenerationSession((item,), lib, knowledge_revision=REVISION, allow_synthetic=True)
        draft.answer("category:commercial", "specify")
        draft.answer("commercial_use", "conditional")
        for value in ("sponsor use", "ordinary paid consulting", "institutional research"):
            q = draft.next_question()
            self.assertEqual(q["id"], "condition:commercial_use")
            self.assertEqual(q["condition_choices"], ["institutional research"])
            self.assertFalse(draft.package()["LICENSE"])
            draft.answer(q["id"], value)
        self.assertEqual(draft.package()["LICENSE"].strip(), "Test use for institutional research.")


    def test_documented_question_across_choose_compare_and_generate(self):
        from tools.licensing_framework import load_category_prompts
        from tools.selection_engine import SelectionSession

        root = Path(__file__).resolve().parents[1]
        guide = (root / "docs/ADAPTIVE_LICENSING.md").read_text(encoding="utf-8")
        section = guide.split("### Try a new question without changing production knowledge", 1)[1]
        example = json.loads(section.split("```json", 1)[1].split("```", 1)[0])
        key = example["id"]
        catalog = json.loads((root / "licensing/attributes/v1.json").read_bytes())
        catalog["attributes"].append(example)
        terms = load_definitions(encode(catalog))
        prompts = load_category_prompts(encode(catalog))
        parents = {term.id: term for term in terms}
        self.assertFalse(parents[key].applies({"use_software": "prohibit"}, parents))
        self.assertTrue(parents[key].applies({"use_software": "conditional"}, parents))

        def choose():
            selection = SelectionSession(KnowledgeSnapshot.from_fixture(terms, rows))
            selection.answer("use_software", "permit", strength="mandatory")
            selection.answer(key, "permit", strength="mandatory")
            return selection

        rows = [{"id": name, "name": name, "facts": {"use_software": "permit"}}
                for name in ("a", "b")]
        missing = choose()
        self.assertIsNone(missing.result()["recommended"])
        row, = missing.compare_profiles("a", "b", attribute_id=key)["rows"]
        self.assertEqual(row["classification"], "insufficient_evidence")
        self.assertEqual(row["comparison"], "both_missing")
        rows[0]["facts"][key] = "permit"
        rows[1]["facts"][key] = "prohibit"
        self.assertEqual(choose().result()["recommended"]["id"], "a")

        empty = unqualified_shipped_library({"schema_version": "1.0.0", "knowledge_revision": REVISION})
        draft = GenerationSession(terms, empty, knowledge_revision=REVISION, category_prompts=prompts)
        draft.answer("category:usage", "specify")
        draft.answer("use_software", "permit")
        self.assertEqual(draft.next_question()["text"], example["question"])
        draft.answer(key, "permit")
        package = draft.package()
        self.assertFalse(package["LICENSE"])
        self.assertIn((key, "permit"), [(item["attribute"], item["decision"])
                                        for item in package["review.json"]["unsupported_provisions"]])

    def test_checkpoint_preserves_suspended_details_and_validates_them(self):
        draft = session()
        draft.answer("category:commercial", "specify")
        draft.answer("commercial_use", "conditional", parameters={"threshold": 350})
        draft.answer("commercial_redistribution", "permit")
        draft.revise("category:commercial", "no_preference")
        saved = draft.checkpoint()
        def restore():
            return GenerationSession.from_checkpoint(definitions(), draft.library, saved,
                                                     knowledge_revision=REVISION, allow_synthetic=True)
        resumed = restore()
        self.assertEqual(resumed.checkpoint(), saved)
        self.assertEqual(resumed.next_question(), draft.next_question())
        self.assertEqual(resumed.specification()["decisions"], [])
        resumed.revise("category:commercial", "specify")
        self.assertEqual(resumed.answer_status()["active"]["commercial_redistribution"], "permit")
        self.assertEqual(resumed.answers["commercial_use"]["parameters"]["threshold"], 350)
        saved["answers"]["commercial_use"]["parameters"]["threshold"] = -1
        with self.assertRaises(GenerationError):
            restore()
        self.assertEqual(draft.answers["commercial_use"]["parameters"]["threshold"], 350)
        draft.remove("commercial_use")
        self.assertNotIn("350", json.dumps(draft.checkpoint()))

    def test_supporting_text_requires_an_operative_parent(self):
        support = clause("coverage-form", "Coverage: src/main.py", [])
        support["supporting"] = True
        grant = clause("bounded-grant", "Recipients may run this listed work.",
                       [("usage", "permit")], requires=("coverage-form",), order=1)
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [grant, support], "rules": []}
        active = GenerationSession((definitions()[0],), ClauseLibrary(
            data, selected_claims=SELECTED, synthetic=True),
            knowledge_revision=REVISION, allow_synthetic=True)
        active.answer("category:usage", "specify")
        active.answer("usage", "permit")
        package = active.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual(package["LICENSE"],
                         "Recipients may run this listed work.\n\nCoverage: src/main.py\n")
        # A supporting unit can become ineligible after the session begins.
        # Dependency expansion must recheck it before emitting either unit.
        with patch.object(active.library, "_reuse_current",
                          side_effect=lambda row: row["id"] != "coverage-form"):
            self.assertNotIn(("usage", "permit"), active.library.available_expressions(active.context))
            withdrawn = active.package()
            self.assertIn("Reuse authorization", active.next_question()["text"])
        self.assertIn("required supporting clause",
                      withdrawn["review.json"]["unsupported_provisions"][0]["reason"])
        self.assertIsNone(withdrawn["LICENSE"])
        self.assertEqual(withdrawn["status"], "unsupported")
        alternative = clause("independent-grant", "Recipients may run the program.",
                             [("usage", "permit")], order=2)
        fallback = ClauseLibrary({**data, "clauses": [grant, support, alternative]},
                                 selected_claims=SELECTED, synthetic=True)
        with patch.object(fallback, "_reuse_current",
                          side_effect=lambda row: row["id"] != "coverage-form"):
            self.assertIn(("usage", "permit"), fallback.available_expressions(active.context))
            session_with_choice = GenerationSession((definitions()[0],), fallback,
                                                    knowledge_revision=REVISION, allow_synthetic=True)
            session_with_choice.answer("category:usage", "specify")
            session_with_choice.answer("usage", "permit")
            self.assertEqual(session_with_choice.package()["LICENSE"],
                             "Recipients may run the program.\n")
        with self.assertRaisesRegex(ClauseError, "supporting clause needs an operative parent"):
            ClauseLibrary({**data, "clauses": [support]},
                          selected_claims=SELECTED, synthetic=True)
        with self.assertRaisesRegex(ClauseError, "supporting clause cannot express one"):
            ClauseLibrary({**data, "clauses": [grant, {**support,
                "expresses": [{"attribute": "usage", "decision": "permit"}]}]},
                selected_claims=SELECTED, synthetic=True)

    def test_unassessed_requested_context_withholds_license(self):
        record = clause("scoped-use", "Recipients may run this synthetic work.",
                        [("usage", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        definition = definitions()[0]
        current = GenerationSession((definition,), ClauseLibrary(
            data, selected_claims=SELECTED, synthetic=True),
            knowledge_revision=REVISION, allow_synthetic=True,
            context={"material": "software", "jurisdiction": "zone-a"})
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        unsupported = current.package()
        self.assertEqual(unsupported["status"], "unsupported")
        self.assertIsNone(unsupported["LICENSE"])
        self.assertEqual(unsupported["review.json"]["unsupported_provisions"][0]
                         ["context_dimensions"], ["jurisdiction"])
        self.assertEqual(current.next_question()["unassessed_context"], ["jurisdiction"])
        old = current.state()
        for invalid in (None, [], {"jurisdiction": " "}, {"region": 2}):
            with self.assertRaisesRegex(GenerationError, "invalid generation context"):
                current.revise_context(invalid)
            self.assertEqual(current.state(), old)
        replacement = {"material": "software"}
        current.revise_context(replacement)
        replacement["jurisdiction"] = "zone-a"
        self.assertEqual(current.state()["answers"], old["answers"])
        self.assertNotIn("jurisdiction", current.history[-1]["context"])
        self.assertIsNotNone(current.package()["LICENSE"])
        current.revise_context(old["context"])
        self.assertIsNone(current.package()["LICENSE"])
        record["applicability"] = {"jurisdiction": "zone-a"}
        covered = GenerationSession((definition,), ClauseLibrary(
            data, selected_claims=SELECTED, synthetic=True),
            knowledge_revision=REVISION, allow_synthetic=True,
            context={"material": "software", "jurisdiction": "zone-a"})
        covered.answer("category:usage", "specify")
        covered.answer("usage", "permit")
        self.assertEqual(covered.package()["status"], "synthetic-test-only")
        generic = clause("generic-first", "Generic synthetic permission.",
                         [("usage", "permit")], order=1)
        record["order"] = 2
        data["clauses"].insert(0, generic)
        competing = GenerationSession((definition,), ClauseLibrary(
            data, selected_claims=SELECTED, synthetic=True),
            knowledge_revision=REVISION, allow_synthetic=True,
            context={"material": "software", "jurisdiction": "zone-a"})
        competing.answer("category:usage", "specify")
        competing.answer("usage", "permit")
        selected = competing.package()
        self.assertEqual(selected["status"], "synthetic-test-only")
        self.assertIn(record["text"], selected["LICENSE"])
        self.assertNotIn(generic["text"], selected["LICENSE"])

    def test_nested_dependency_scope_controls_wording_and_recovery(self):
        grant = clause("grant", "Use.", [("usage", "permit")], requires=["middle"])
        middle = clause("middle", "Detail.", [("usage", "permit")], requires=["support"])
        support = clause("support", "Scope.", [])
        support["supporting"] = True
        support["applicability"] = {"jurisdiction": "zone-a"}
        catalog = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                   "clauses": [grant, middle, support], "rules": []}
        checked = ClauseLibrary(catalog, selected_claims=SELECTED, synthetic=True)
        self.assertEqual(checked.available_expressions({}), set())
        active = GenerationSession((definitions()[0],), checked,
                                   knowledge_revision=REVISION, allow_synthetic=True)
        active.answer("category:usage", "specify")
        active.answer("usage", "permit")
        self.assertEqual(active.next_question()["missing_context"], ["jurisdiction"])
        self.assertIsNone(active.package()["LICENSE"])
        active.revise_context({"jurisdiction": "zone-b"})
        self.assertEqual(active.next_question()["mismatched_context"], ["jurisdiction"])
        active.revise_context({"jurisdiction": "zone-a"})
        self.assertEqual(active.next_question()["unassessed_context"], ["jurisdiction"])
        self.assertIsNone(active.package()["LICENSE"])

    def test_required_clause_explains_skipped_decision_without_imposing_it(self):
        grant = clause("linked-grant", "Commercial use.", [("commercial_use", "permit")],
                       requires=["warranty-term"])
        warranty = clause("warranty-term", "Warranty.", [("warranty", "require")])
        current = session(extra_clauses=[grant, warranty])
        current.answer("category:usage", "no_preference")
        current.answer("category:warranty", "no_preference")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "permit")
        current.answer("commercial_redistribution", "no_preference")
        question = current.next_question()
        self.assertEqual(question["kind"], "unsupported")
        self.assertIn("category:warranty", question["question_ids"])
        self.assertEqual(question["linked_decisions"][0]["attribute"], "warranty")
        self.assertNotIn("warranty", current.answers)
        self.assertIsNone(current.package()["LICENSE"])
        before = current.checkpoint()
        preview = current.preview_linked_decisions()
        self.assertEqual(list(preview["changes"].items()),
                         [("category:warranty", "specify"), ("warranty", "require")])
        self.assertEqual(current.checkpoint(), before)
        self.assertNotIn("warranty", current.answers)
        self.assertIsNone(current.package()["LICENSE"])
        update = current.apply_revisions(preview["changes"])
        self.assertEqual(update["next_question"], preview["next_question"])
        self.assertIn("Warranty.", current.package()["LICENSE"])
        with self.assertRaisesRegex(GenerationError, "no linked wording"):
            current.preview_linked_decisions()

    def test_scoped_dependency_retries_qualified_alternative(self):
        dependent = clause("dependent-first", "Dependent synthetic permission.",
                           [("usage", "permit")],
                           requires=("unscoped-required",), order=1)
        dependent["applicability"] = {"jurisdiction": "zone-a"}
        independent = clause("independent-second", "Independent synthetic permission.",
                             [("usage", "permit")], order=2)
        independent["applicability"] = {"jurisdiction": "zone-a"}
        required = clause("unscoped-required", "Unscoped dependent text.",
                          [("usage", "permit")], order=99)
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [dependent, independent, required], "rules": []}
        scope = {"material": "software", "jurisdiction": "zone-a"}
        blocked = ClauseLibrary({**data, "clauses": [dependent, required]},
                                selected_claims=SELECTED, synthetic=True)
        self.assertEqual(blocked.available_expressions(scope), set())
        issue, = blocked.compose({"usage": "permit"}, context=scope)["unsupported"]
        self.assertEqual(issue["context_dimensions"], ["jurisdiction"])
        current = GenerationSession((definitions()[0],), ClauseLibrary(
            data, selected_claims=SELECTED, synthetic=True),
            knowledge_revision=REVISION, allow_synthetic=True,
            context=scope)
        self.assertEqual(current.library.available_expressions(scope), {("usage", "permit")})
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        package = current.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertIn(independent["text"], package["LICENSE"])
        self.assertNotIn(dependent["text"], package["LICENSE"])
        self.assertNotIn(required["text"], package["LICENSE"])

    def test_catalog_number_bound_preserves_exact_large_integer(self):
        raw = (b'{"version":"1.0.0","attributes":[{'
               b'"id":"usage","category":"usage","question":"May recipients use it?",'
               b'"complexity":1,"options":["permit","no_preference"],'
               b'"parameters":{"limit":{"type":"number","prompt":"Limit?",'
               b'"min":9007199254740993.0}}}]}')
        loaded = load_definitions(raw)
        bound = loaded[0].parameters["limit"]["min"]
        self.assertEqual(bound, 9007199254740993)
        self.assertIs(type(bound), int)
        current = GenerationSession(loaded, library(),
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        with self.assertRaisesRegex(GenerationError, "below the minimum"):
            current.answer("usage", "permit", parameters={"limit": 9007199254740992})
        current.answer("usage", "permit", parameters={"limit": 9007199254740993})

    def test_incomplete_preview_checks_populated_json_schemas(self):
        current = session()
        self.assertEqual(current.package()["status"], "incomplete")
        invalid = current.specification()
        invalid.pop("schema_version")
        with patch.object(current, "specification", return_value=invalid):
            with self.assertRaisesRegex(DataError, "generated package schema"):
                current.package()

    def test_parameter_placeholders_cannot_alias_across_attributes(self):
        colliding = (
            AttributeDefinition(
                id="a_b", category="usage", question="First?", complexity=1,
                options=("permit", "no_preference"),
                parameters={"c": {"type": "string", "prompt": "First detail?"}}),
            AttributeDefinition(
                id="a", category="usage", question="Second?", complexity=1,
                options=("permit", "no_preference"),
                parameters={"b_c": {"type": "string", "prompt": "Second detail?"}}),
        )
        empty = ClauseLibrary({"schema_version": "1.0.0",
                               "knowledge_revision": REVISION,
                               "clauses": [], "rules": []})
        with self.assertRaisesRegex(GenerationError,
                                    "ambiguous license text variable A_B_C"):
            GenerationSession(colliding, empty, knowledge_revision=REVISION)

    def test_condition_replay_honors_declared_format(self):
        definition = AttributeDefinition(
            id="use_software", category="usage", question="Use?", complexity=1,
            options=("conditional", "no_preference"),
            parameters={"condition": {
                "type": "string", "prompt": "Which projects?",
                "required_when": ["conditional"], "min": 4, "max": 8,
                "pattern": r"[A-Z]+"}})
        empty = ClauseLibrary({"schema_version": "1.0.0",
                               "knowledge_revision": REVISION,
                               "clauses": [], "rules": []}, synthetic=True)
        current = GenerationSession((definition,), empty, knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("use_software", "conditional",
                       parameters={"condition": "ALPHA"})
        revision = current.revision
        for invalid in ("abc", "TOOLONGER", "lower"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(GenerationError):
                    current.answer("condition:use_software", invalid)
                self.assertEqual(current.revision, revision)
                self.assertEqual(current.answers["use_software"]["parameters"]["condition"],
                                 "ALPHA")
        current.answer("condition:use_software", "BETA")
        self.assertEqual(current.answers["use_software"]["parameters"]["condition"],
                         "BETA")

    def test_unqualified_commercial_question_describes_intent_only(self):
        root = Path(__file__).resolve().parent.parent
        definitions = load_definitions(root / "licensing/attributes/v1.json")
        revision = json.loads((root / "licensing/clauses/v1.json").read_bytes())["knowledge_revision"]
        empty = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": revision,
                               "clauses": [], "rules": [], "equivalences": []})
        current = GenerationSession(definitions, empty, knowledge_revision=revision)
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("commercial_redistribution", "prohibit")
        summary = current.package()["summary.txt"]
        self.assertIn("commercial product? Do not allow this.", summary)
        self.assertNotIn("Drafting note:", summary)
        self.assertNotIn("would need separate permission", summary)
        self.assertNotIn("Intended effect:", summary)

    def test_production_session_binds_clause_evidence_to_same_validated_export(self):
        report = {"repository": "software-commons/license-index",
                  "synthetic": False, "outcome": "structure-and-recorded-review-qualified",
                  "release": REVISION, "source_commit": "a" * 40}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            {"release": report, "entities": [], "claims": []}, definitions())
        catalog = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                   "clauses": [], "rules": []}
        selected = ClauseLibrary(catalog)
        current = GenerationSession(snapshot, selected)
        # An equally digested catalog is not the validated session object.
        current.library = ClauseLibrary(catalog)
        with self.assertRaisesRegex(GenerationError, "records changed after session validation"):
            current.package()
        current.library = selected
        unselected = ClauseLibrary(catalog, selected_claims=[
            {"kind": "claim", "id": "unselected-clause-meaning", "revision": 1}])
        with self.assertRaisesRegex(GenerationError, "same validated selection"):
            GenerationSession(snapshot, unselected)
        current.library = unselected
        with self.assertRaisesRegex(GenerationError, "same validated selection"):
            current.package()

    def test_validated_clause_rows_are_detached_and_immutable(self):
        record = clause("frozen-grant", "Original text.", [("usage", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        record["text"] = "Altered after validation."
        self.assertEqual(checked.clauses["frozen-grant"]["text"], "Original text.")
        with self.assertRaises(TypeError):
            checked.clauses["frozen-grant"]["text"] = "Altered in session."
        self.assertEqual(checked.compose({"usage": "permit"})["text"],
                         "Original text.\n")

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

    def test_termination_revision_reports_changed_warning_once(self):
        terms = load_definitions(Path(__file__).resolve().parents[1] / "licensing/attributes/v1.json")
        session = GenerationSession(terms, library(), knowledge_revision=REVISION,
                                    allow_synthetic=True)
        session.answer("category:termination", "specify")
        session.answer("termination_for_breach", "require")
        session.answer("reinstatement_after_cure", "explicit_absence")
        revised = session.revise("category:termination", "explicit_absence")
        warning, = [item for item in revised["new_notifications"]
                    if item["id"] == "omitted-termination"]
        self.assertIn("termination or reinstatement", warning["message"])
        again = session.revise("category:termination", "explicit_absence")
        self.assertEqual([], again["new_notifications"])
        resumed = session.revise("category:termination", "specify")
        self.assertTrue(any("omit reinstatement" in item["message"]
                            for item in resumed["new_notifications"]))

    def test_governing_law_review_is_contextual_and_does_not_repeat(self):
        terms = load_definitions(Path(__file__).resolve().parents[1] / "licensing/attributes/v1.json")
        session = GenerationSession(terms, library(), knowledge_revision=REVISION,
                                    allow_synthetic=True)
        session.answer("category:legal_administration", "specify")
        choice = session.answer("governing_law", "require")
        notice, = [item for item in choice["new_notifications"]
                   if item["id"] == "governing-law-scope"]
        self.assertEqual("procedural-uncertainty", notice["qualification"])
        self.assertIn("jurisdiction", notice["message"])
        detail = session.answer("parameter:governing_law:jurisdiction", "Example")
        self.assertNotIn(notice, detail["new_notifications"])
        session.revise("governing_law", "no_preference")
        self.assertNotIn(notice, session.analyze()["risks"])

    def test_distribution_duties_need_both_bans_for_transfer_warning(self):
        from itertools import product
        terms = load_definitions(Path(__file__).resolve().parents[1] / "licensing/attributes/v1.json")
        options = {term.id: [None, *term.options] for term in terms}
        for duty, suffix in (
            ("preserve_copyright_notice", "copyright-notices"),
            ("give_attribution", "author-credit"),
            ("carry_notice_attributions", "notice-attributions"),
            ("mark_changes", "distributed-changes"),
            ("reciprocity_file", "distributed-files"),
        ):
            keys = ("redistribute_source", "redistribute_binary", duty)
            for values in product(*(options[key] for key in keys)):
                decisions = {k: v for k, v in zip(keys, values) if v is not None}
                notices = list(GenerationSession._scope_reviews(decisions))
                expected = (values[:2] == ("prohibit", "prohibit")
                            and values[2] in {"require", "conditional"})
                self.assertEqual([r["id"] for r in notices],
                                 ["scope-review-" + suffix] if expected else [], decisions)

    def test_cross_category_scope_questions_follow_only_active_decisions(self):
        from tools.licensing_cli import _generation_notice
        terms = load_definitions(Path(__file__).resolve().parents[1] / "licensing/attributes/v1.json")
        sharing = ("redistribute_source", "redistribute_binary")
        cases = (
            ("network-sharing", ("redistribute_source",), "network_source_offer", "require"),
            ("network-sharing", ("share_modifications",), "network_source_offer", "require"),
            ("hosting", ("hosted_service_use",), "network_source_offer", "require"),
            ("commercial", ("commercial_use",), "commercial_redistribution", "permit"),
            ("source", ("redistribute_source",), "source_disclosure", "require"),
            ("changes", ("modify_software",), "mark_changes", "require"),
            ("changed-files", ("share_modifications",), "reciprocity_file", "require"),
            ("commercial-copies", sharing, "commercial_redistribution", "permit"),
            ("modified-copies", sharing, "share_modifications", "permit"),
            ("combined-work", sharing, "reciprocity_work", "require"),
            ("copyright-notices", sharing, "preserve_copyright_notice", "require"),
            ("author-credit", sharing, "give_attribution", "require"),
            ("notice-attributions", sharing, "carry_notice_attributions", "require"),
            ("distributed-changes", sharing, "mark_changes", "require"),
            ("distributed-files", sharing, "reciprocity_file", "require"),
            ("training", ("use_software",), "ai_training", "permit"),
            ("promotion-marks", ("promotional_name_use",), "trademark_use", "permit"),
            ("promotion-names", ("trademark_use",), "promotional_name_use", "permit"),
            ("copyright-changes", ("share_modifications",), "copyright_grant", "permit"),
        )
        for key, restrictions, target, choice in cases:
            for state in (choice, "conditional"):
                with self.subTest(key=key, state=state):
                    draft = GenerationSession(terms, library(), knowledge_revision=REVISION,
                                              allow_synthetic=True)
                    decisions = dict.fromkeys(restrictions, "prohibit")
                    if "share_modifications" in (*restrictions, target):
                        decisions = {"modify_software": "permit", **decisions}
                    if target == "source_disclosure":
                        decisions["redistribute_binary"] = "permit"
                    for category in sorted({draft.by_id[k].category for k in (*decisions, target)}):
                        draft.answer("category:" + category, "specify")
                    for name, value in decisions.items():
                        draft.answer(name, value)
                    update = draft.answer(target, state)
                    notice, = [r for r in update["new_notifications"]
                               if r["id"] == "scope-review-" + key]
                    self.assertEqual(notice["question_ids"], [*restrictions, target])
                    self.assertEqual(notice["qualification"], "procedural-uncertainty")
                    self.assertIn(target, _generation_notice(notice))
                    self.assertIn(notice, draft.package()["review.json"]["risks"])
                    self.assertNotIn(notice, draft.revise(target, state)["new_notifications"])
                    category = "category:" + draft.by_id[target].category
                    update = draft.revise(category, "no_preference")
                    self.assertIn(target, update["suspended_answers"])
                    saved = json.loads(encode(draft.checkpoint()))
                    draft = GenerationSession.from_checkpoint(
                        terms, draft.library, saved, knowledge_revision=REVISION, allow_synthetic=True)
                    self.assertNotIn(notice, draft.analyze()["risks"])
                    update = draft.revise(category, "specify")
                    self.assertIn(target, update["restored_answers"])
                    self.assertEqual(update["new_notifications"].count(notice), 1)
                    active = GenerationSession.from_checkpoint(
                        terms, draft.library, json.loads(encode(draft.checkpoint())),
                        knowledge_revision=REVISION, allow_synthetic=True)
                    self.assertEqual(active.package()["review.json"]["risks"].count(notice), 1)
                    active.remove(target)
                    self.assertNotIn(notice, active.analyze()["risks"])
                    draft.revise(restrictions[0], "no_preference")
                    self.assertNotIn(notice, draft.analyze()["risks"])
                    self.assertEqual(draft.answer_status()["active"][target], state)
                    self.assertIn(notice, draft.revise(restrictions[0], "prohibit")["new_notifications"])

    def test_conditional_scope_reviews_follow_active_choices_and_revisions(self):
        terms = load_definitions(Path(__file__).resolve().parents[1] / "licensing/attributes/v1.json")
        for key in ("commercial_use", "patent_grant", "trademark_use", "ai_training",
                    "reciprocity_file", "reciprocity_work", "termination_for_breach"):
            with self.subTest(key=key):
                current = GenerationSession(terms, library(), knowledge_revision=REVISION,
                                            allow_synthetic=True)
                category = "category:" + current.by_id[key].category
                current.answer(category, "specify")
                outcome = current.answer(key, "conditional")
                expected = "conditional-scope-" + key
                notice, = [r for r in outcome["new_notifications"] if r["id"] == expected]
                self.assertEqual(notice["qualification"], "procedural-uncertainty")
                again = current.revise(key, "conditional")
                self.assertNotIn(notice, again["new_notifications"])
                current.revise(category, "no_preference")
                self.assertNotIn(notice, current.analyze()["risks"])
                current.revise(category, "specify")
                current.revise(key, "no_preference")
                self.assertNotIn(notice, current.analyze()["risks"])

    def test_termination_warning_names_only_the_omitted_provision(self):
        terms = (
            AttributeDefinition(id="termination_for_breach", category="termination",
                                complexity=1, question="End rights after breach?",
                                options=("require", "explicit_absence", "no_preference")),
            AttributeDefinition(id="reinstatement_after_cure", category="termination",
                                complexity=2, question="Restore rights after cure?",
                                options=("permit", "explicit_absence", "no_preference"),
                                activate_when={"termination_for_breach": ("require",)}),
        )
        current = GenerationSession(terms, library(), knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:termination", "specify")
        current.answer("termination_for_breach", "require")
        current.answer("reinstatement_after_cure", "explicit_absence")
        warning = next(row["message"] for row in current.analyze()["risks"]
                       if row["id"] == "omitted-termination")
        self.assertIn("omit reinstatement", warning)
        self.assertIn("requested termination", warning)
        self.assertNotIn("selected termination", warning)
        self.assertNotIn("no contractual termination", warning)
        self.assertIsNone(current.package()["LICENSE"])
        root = Path(__file__).resolve().parents[1]
        shipped = load_definitions(root / "licensing/attributes/v1.json")
        catalog = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        shipped_session = GenerationSession(shipped, unqualified_shipped_library(catalog),
                                            knowledge_revision=catalog["knowledge_revision"])
        shipped_session.answer("category:termination", "specify")
        shipped_session.answer("termination_for_breach", "require")
        shipped_session.answer("reinstatement_after_cure", "explicit_absence")
        self.assertTrue(any(row["id"] == "omitted-termination"
                            for row in shipped_session.analyze()["risks"]))
        current.revise("category:termination", "explicit_absence")
        warning = next(row["message"] for row in current.analyze()["risks"]
                       if row["id"] == "omitted-termination")
        self.assertIn("omit a contractual termination or reinstatement", warning)

    def test_unrendered_package_review_reports_requested_omission(self):
        empty = ClauseLibrary({"schema_version": "1.0.0",
                               "knowledge_revision": REVISION,
                               "clauses": [], "rules": []},
                              selected_claims=SELECTED, synthetic=True)
        current = GenerationSession(definitions(), empty,
                                    knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:warranty", "explicit_absence")
        package = current.package()
        self.assertIsNone(package["LICENSE"])
        warning = next(row["message"] for row in package["review.json"]["risks"]
                       if row["id"] == "omitted-warranty")
        self.assertIn("You asked to omit", warning)
        self.assertNotIn("This draft will contain", warning)

    def test_unselected_second_attribute_consequence_is_hidden_everywhere(self):
        explained = AttributeDefinition(
            id="usage", category="usage", question="May recipients run it?",
            complexity=1, options=("permit", "no_preference"),
            consequences={"permit": "Unqualified legal effect assertion."})
        snapshot = KnowledgeSnapshot(
            REVISION, (explained,), (), "synthetic", None,
            "unqualified-working-tree")
        current = GenerationSession(snapshot, library(), allow_synthetic=True)
        current.answer("category:usage", "specify")
        self.assertEqual(current.next_question()["consequences"], {})
        current.answer("usage", "permit")
        self.assertNotIn("Unqualified legal effect assertion.",
                         current.package()["summary.txt"])

    def test_unselected_question_consequences_do_not_make_legal_claims(self):
        root = Path(__file__).resolve().parents[1]
        shipped = load_definitions(root / "licensing/attributes/v1.json")
        catalog = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shipped, unqualified_shipped_library(catalog),
                                    knowledge_revision=catalog["knowledge_revision"])
        current.answer("category:termination", "specify")
        current.answer("termination_for_breach", "require")
        question = current.next_question()
        self.assertEqual(question["id"], "reinstatement_after_cure")
        self.assertNotIn("explicit_absence", question["consequences"])
        current.answer("reinstatement_after_cure", "explicit_absence")
        summary = current.package()["summary.txt"]
        self.assertNotIn("effect of curing", summary)
        spoofed = KnowledgeSnapshot(
            catalog["knowledge_revision"], shipped, (), "archive-observation",
            "a" * 40, "synthetic")
        for permitted in (False, True):
            with self.subTest(allow_synthetic=permitted):
                session = GenerationSession(
                    spoofed, unqualified_shipped_library(catalog), allow_synthetic=permitted)
                self.assertEqual(session.question_vocabulary_qualification,
                                 "unverified")
                session.answer("category:termination", "specify")
                session.answer("termination_for_breach", "require")
                self.assertNotIn("explicit_absence",
                                 session.next_question()["consequences"])

    def test_unverified_option_label_cannot_reverse_recorded_decision(self):
        definition = AttributeDefinition(
            id="usage", category="usage", question="May recipients use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"),
            option_labels={"prohibit": "Allow this"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (),
                                     "archive-observation", "a" * 40)
        catalog = library()
        current = GenerationSession(snapshot, catalog, allow_synthetic=True)
        current.answer("category:usage", "specify")
        self.assertEqual(current.next_question()["option_labels"]["prohibit"],
                         "Do not allow this")
        current.answer("usage", "prohibit")
        self.assertEqual(current.package()["license.json"]["decisions"][0]["decision"],
                         "prohibit")
        self.assertIn("May recipients use it? Do not allow this.",
                      current.package()["summary.txt"])

    def test_selected_terms_do_not_trust_unqualified_question_pattern(self):
        definition = AttributeDefinition(
            id="usage", category="usage", complexity=1,
            question="Set a usage condition?", options=("conditional", "no_preference"),
            parameters={"detail": {"type": "string", "prompt": "What detail?",
                                   "pattern": "(a+)+$"}})
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": REVISION, "source_commit": "a" * 40},
                  "entities": [], "claims": []}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition,),
            question_vocabulary_qualification="unqualified-working-tree")
        empty = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                               "clauses": [], "rules": [], "equivalences": []})
        current = GenerationSession(snapshot, empty)
        current.answer("category:usage", "specify")
        with self.assertRaisesRegex(GenerationError, "unverified format constraint"):
            current.answer("usage", "conditional",
                           parameters={"detail": "a" * 64 + "!"})

    def test_archive_parameter_pattern_is_not_executed(self):
        definition = AttributeDefinition(
            id="usage", category="usage", complexity=1,
            question="Set a usage condition?", options=("conditional", "no_preference"),
            parameters={"detail": {"type": "string", "prompt": "What detail?",
                                   "pattern": "(a+)+$"}})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (),
                                     "archive-observation", "a" * 40)
        empty = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                               "clauses": [], "rules": [], "equivalences": []})
        current = GenerationSession(snapshot, empty)
        current.answer("category:usage", "specify")
        with self.assertRaisesRegex(GenerationError, "unverified format constraint"):
            current.answer("usage", "conditional",
                           parameters={"detail": "a" * 64 + "!"})

    def test_large_integer_parameter_is_finite_without_float_conversion(self):
        current = session()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        large = 10 ** 309
        current.answer("parameter:commercial_use:threshold", large)
        self.assertEqual(current.answers["commercial_use"]["parameters"]["threshold"], large)

    def test_large_integer_number_bounds_load_without_float_conversion(self):
        large = 10 ** 309
        bounded = AttributeDefinition(
            id="large_bound", category="synthetic", complexity=1,
            question="What is the value?", options=("conditional", "no_preference"),
            parameters={"amount": {"type": "number", "prompt": "Amount?",
                                   "required_when": ["conditional"],
                                   "min": large, "max": large + 1}},
        )
        self.assertEqual(bounded.parameters["amount"]["min"], large)

    def test_unicode_line_separator_is_rejected_at_input_and_composition(self):
        current = session()
        with self.assertRaisesRegex(GenerationError, "single-line"):
            current.answer("variable:PROJECT_NAME", "First\u2028Second")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        with self.assertRaisesRegex(GenerationError, "single-line"):
            current.answer("condition:commercial_use", "First\u2028Second")
        with self.assertRaisesRegex(ClauseError, "single-line"):
            library().compose({"usage": "permit"},
                              variables={"PROJECT_NAME": "First\u2028Second"})

    def test_remove_withdraws_category_and_recorded_detail(self):
        current = session()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        current.answer("parameter:commercial_use:threshold", 100)
        current.remove("parameter:commercial_use:threshold")
        self.assertEqual(current.next_question()["id"],
                         "parameter:commercial_use:threshold")
        current.answer("parameter:commercial_use:threshold", 200)
        current.remove("category:commercial")
        self.assertNotIn("commercial", current.category_answers)
        self.assertEqual(current.next_question()["id"], "category:commercial")
        self.assertFalse(any(row["attribute"] == "commercial_use"
                             for row in current.specification()["decisions"]))

    def test_conflict_preempts_unrelated_questions_and_points_to_recorded_omission(self):
        rule = {"id": "omitted-warranty-conflict", "version": "1.0.0",
                "kind": "contradiction", "message": "An express disclaimer is required.",
                "when": [{"attribute": "usage", "decision": "permit"},
                         {"attribute": "warranty", "decision": "explicit_absence"}],
                "question_ids": ["warranty"], "qualification": INTERACTION}
        current = session(rules=[rule])
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        update = current.answer("category:warranty", "explicit_absence")
        question = update["next_question"]
        self.assertEqual(question["id"], "resolve:omitted-warranty-conflict")
        self.assertEqual(question["question_ids"], ["category:warranty", "usage"])
        self.assertNotIn("commercial", current.category_answers)
        self.assertIsNone(current.package()["LICENSE"])
        revised = current.revise(question["question_ids"][0], "specify")
        self.assertEqual(revised["next_question"]["id"], "warranty")
        self.assertEqual(current.answers["usage"]["decision"], "permit")
        question = current.answer("warranty", "explicit_absence")["next_question"]
        self.assertEqual(question["question_ids"], ["warranty", "usage"])
        self.assertEqual(current.remove("warranty")["next_question"]["id"], "warranty")

    def test_reopening_category_reports_retained_choices_without_revealing_inactive_values(self):
        current = session()
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional", parameters={"threshold": 12345})
        current.answer("commercial_redistribution", "no_preference")
        hidden = current.revise("category:commercial", "no_preference")
        keys = ["commercial_redistribution", "commercial_use"]
        self.assertEqual(hidden["suspended_answers"], keys)
        self.assertEqual(current.answer_status(), {
            "active": {}, "suspended": keys, "unanswered": ["usage", "warranty"]})
        self.assertEqual(current.specification()["decisions"], [])
        restored = current.revise("category:commercial", "specify")
        self.assertEqual(restored["restored_answers"], keys)
        self.assertEqual(current.answer_status()["active"],
                         {"commercial_use": "conditional", "commercial_redistribution": "no_preference"})
        self.assertEqual(current.specification()["decisions"][0]["parameters"], {"threshold": 12345})
        self.assertEqual(current.remove("commercial_use")["suspended_answers"],
                         ["commercial_redistribution"])
        self.assertEqual(current.answer("commercial_use", "permit")["restored_answers"],
                         ["commercial_redistribution"])

    def test_linked_wording_explains_skipped_category_without_filling_it_in(self):
        combined = clause("combined", "Commercial use and warranty.",
                          [("commercial_use", "permit"), ("warranty", "require")], order=30)
        current = session(extra_clauses=[combined])
        current.answer("category:usage", "no_preference")
        current.answer("category:warranty", "no_preference")
        current.answer("category:commercial", "specify")
        update = current.answer("commercial_use", "permit")
        notice, = [row for row in update["new_notifications"] if row["id"] == "skipped-wording:warranty"]
        self.assertEqual(notice["question_ids"], ["category:warranty"])
        self.assertIn("warranty (require)", notice["message"])
        later = current.answer("commercial_redistribution", "no_preference")
        self.assertNotIn(notice, later["new_notifications"])
        question = current.next_question()
        self.assertEqual(question["kind"], "unsupported")
        self.assertIn("category:warranty", question["question_ids"])
        detail, = question["linked_decisions"]
        self.assertEqual((detail["attribute"], detail["decision"]), ("warranty", "require"))
        self.assertNotIn("warranty", current.answers)
        self.assertIsNone(current.package()["LICENSE"])
        current.revise("category:warranty", "specify")
        self.assertNotIn(notice, current.analyze()["risks"])
        current.answer("warranty", "require")
        self.assertEqual(current.package()["LICENSE"], "Commercial use and warranty.\n")

    def test_omission_conflicts_follow_shared_wording_and_keep_explicit_intent(self):
        combined = clause("combined", "Commercial use and warranty.",
                          [("commercial_use", "permit"), ("warranty", "require")], order=30)
        separate = clause("separate", "Commercial use.", [("commercial_use", "permit")], order=31)
        for alternatives in ([combined], [combined, separate]):
            current = session(extra_clauses=alternatives)
            current.answer("category:usage", "no_preference")
            current.answer("category:commercial", "specify")
            current.answer("commercial_use", "permit")
            current.answer("commercial_redistribution", "no_preference")
            update = current.answer("category:warranty", "explicit_absence")
            notices = [n for n in update["new_notifications"] if n["id"].startswith("omitted-wording:")]
            question = current.next_question()
            self.assertEqual(current.category_answers["warranty"], "explicit_absence")
            self.assertNotIn("warranty", current.answers)
            if len(alternatives) > 1:
                self.assertEqual(notices, [])
                self.assertNotIn("omission_conflicts", question or {})
                continue
            self.assertEqual(notices[0]["question_ids"], ["category:warranty", "commercial_use"])
            conflict, = question["omission_conflicts"]
            self.assertEqual(conflict["linked_to"], [{"attribute": "commercial_use", "decision": "permit"}])
            self.assertEqual(conflict["attribute"], "warranty")
            self.assertIsNone(current.package()["LICENSE"])
            current.revise("commercial_use", "no_preference")
            self.assertNotIn("omission_conflicts", current.next_question() or {})
            self.assertNotIn(notices[0], current.analyze()["risks"])

    def test_omission_warning_repeats_only_after_the_conflict_clears(self):
        combined = clause("combined", "Commercial use, redistribution and warranty.",
                          [("commercial_use", "permit"), ("commercial_redistribution", "permit"),
                           ("warranty", "require")], order=30)
        current = session(extra_clauses=[combined])
        current.answer("category:warranty", "explicit_absence")
        current.answer("category:commercial", "specify")
        def warnings(update):
            return [n for n in update["new_notifications"] if n["id"].startswith("omitted-wording:")]
        self.assertEqual(len(warnings(current.answer("commercial_use", "permit"))), 1)
        update = current.answer("commercial_redistribution", "permit")
        self.assertFalse(warnings(update))
        risk, = [n for n in current.analyze()["risks"] if n["id"].startswith("omitted-wording:")]
        self.assertEqual(set(risk["question_ids"]), {"category:warranty", "commercial_use",
                                                     "commercial_redistribution"})
        current.revise("category:warranty", "specify")
        self.assertEqual(len(warnings(current.revise("category:warranty", "explicit_absence"))), 1)

    def test_linked_terms_appear_before_skipping_a_category_and_follow_revisions(self):
        from tools.licensing_cli import _show_generation_question
        combined = clause("combined", "Commercial use and warranty.",
                          [("commercial_use", "permit"), ("warranty", "require")], order=30)
        current = session(extra_clauses=[combined])
        current.answer("category:usage", "no_preference")
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "permit")
        current.answer("commercial_redistribution", "no_preference")
        category = current.next_question()
        self.assertEqual(category["id"], "category:warranty")
        link, = category["wording_links"]
        self.assertEqual(link["linked_to"], [{"attribute": "commercial_use", "decision": "permit"}])
        self.assertEqual((link["attribute"], link["decision"]), ("warranty", "require"))
        lines = []
        with patch("tools.licensing_cli._print_line", side_effect=lines.append):
            _show_generation_question(category, current)
        self.assertIn(link["question"], " ".join(lines))
        current.answer("category:warranty", "specify")
        self.assertEqual(current.next_question()["wording_links"], [link])
        current.revise("commercial_use", "prohibit")
        self.assertNotIn("wording_links", current.next_question())
        self.assertNotIn("warranty", current.answers)

    def test_linked_wording_never_presents_one_alternative_as_mandatory(self):
        pair = ("commercial_use", "permit")
        rows = [clause("combined", "Combined.", [pair, ("warranty", "require")], order=30),
                clause("alternative", "Alternative.", [pair, ("usage", "permit")], order=40)]
        model = library(extra_clauses=rows)
        self.assertEqual(model.linked_decisions(pair, dict([pair]), {}), [])
        self.assertEqual(model.pending_wording_links(dict([pair]), {}, {"warranty", "usage"}), {})
        self.assertEqual(model.pending_wording_links(dict([pair]), {"activity": "other"}, {"usage"}), {})
        # Both choices require the same supporting clause, even though
        # they express different additional terms themselves.
        dependent = [dict(row, requires=["support"]) for row in rows]
        support = clause("support", "Supporting condition.",
                         [("commercial_redistribution", "prohibit")], order=5)
        model = library(extra_clauses=[support, *dependent])
        self.assertEqual(model.pending_wording_links(
            dict([pair]), {}, {"usage", "warranty", "commercial_redistribution"}),
            {("commercial_redistribution", "prohibit"): [pair]})
        self.assertEqual(library(extra_clauses=rows[:1]).linked_decisions(
            pair, dict([pair]), {"activity": "other"}), [])

    def test_category_omission_triggers_same_selected_contradiction(self):
        rule = {"id": "omitted-warranty-conflict", "version": "1.0.0",
                "kind": "contradiction", "message": "An express disclaimer is required.",
                "when": [{"attribute": "usage", "decision": "permit"},
                         {"attribute": "warranty", "decision": "explicit_absence"}],
                "question_ids": ["usage", "warranty"],
                "qualification": INTERACTION}
        current = session(rules=[rule])
        current.answer("category:commercial", "no_preference")
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:warranty", "no_preference")
        self.assertNotIn("omitted-warranty-conflict",
                         {item["id"] for item in current.analyze()["issues"]})
        current.revise("category:warranty", "explicit_absence")
        self.assertIn("omitted-warranty-conflict",
                      {item["id"] for item in current.analyze()["issues"]})
        self.assertEqual(current.next_question()["kind"], "resolution")
        self.assertIsNone(current.package()["LICENSE"])
        current.revise("category:warranty", "specify")
        current.answer("warranty", "explicit_absence")
        self.assertIn("omitted-warranty-conflict",
                      {item["id"] for item in current.analyze()["issues"]})

    def test_rule_references_must_exist_in_frozen_question_vocabulary(self):
        base = {"id": "stale-rule", "version": "1.0.0", "kind": "contradiction",
                "when": [{"attribute": "usage", "decision": "permit"}],
                "question_ids": ["warranty"], "message": "Revise the choice.",
                "qualification": INTERACTION}
        invalid = (
            ({**base, "when": [{"attribute": "removed_attribute",
                                "decision": "permit"}]}, "activation decision"),
            ({**base, "when": [{"attribute": "usage", "decision": "require"}]},
             "activation decision"),
            ({**base, "question_ids": ["removed_question"]}, "target question"),
        )
        for rule, message in invalid:
            with self.subTest(rule=rule):
                with self.assertRaisesRegex(ClauseError, message):
                    session(rules=[rule])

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
        with self.assertRaisesRegex(AttributeError, "validated clause library rules is read-only"):
            current.library.rules = ()
        self.assertTrue(any(item["kind"] == "contradiction"
                            for item in current.analyze()["issues"]))
        self.assertTrue(any(item["id"] == "commercial-conflict"
                            for item in current.package()["provenance.json"]["composition_rules"]))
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

    def test_conditional_choice_accepts_scope_with_original_answer(self):
        condition = AttributeDefinition(
            id="special_use", category="usage", complexity=1,
            question="Should use depend on a condition?",
            options=("permit", "conditional", "no_preference"),
        )
        current = GenerationSession((condition,), library(), knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("special_use", "conditional",
                       parameters={"condition": "Only in the stated project"})
        self.assertFalse(any(item["kind"] == "ambiguous-condition"
                             for item in current.analyze()["issues"]))
        self.assertEqual(current.specification()["decisions"][0]["parameters"],
                         {"condition": "Only in the stated project"})
        with self.assertRaisesRegex(GenerationError, "unknown parameter"):
            current.answer("special_use", "permit",
                           parameters={"condition": "Only in the stated project"})
        with self.assertRaisesRegex(GenerationError, "must be an object"):
            current.answer("special_use", "conditional", parameters="x")

    def test_conditional_binary_redistribution_keeps_source_disclosure_active(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:distribution", "specify")
        current.answer("redistribute_binary", "conditional")
        disclosure = next(item for item in shared if item.id == "source_disclosure")
        self.assertEqual(disclosure.activate_when["redistribute_binary"],
                         ("permit", "conditional"))
        self.assertTrue(disclosure.applies({"redistribute_binary": "conditional"}))
        current.answer("source_disclosure", "require")
        decisions = {row["attribute"]: row["decision"]
                     for row in current.specification()["decisions"]}
        self.assertEqual(decisions["redistribute_binary"], "conditional")
        self.assertEqual(decisions["source_disclosure"], "require")
        self.assertNotIn({"term": "source_disclosure", "qualifies": "redistribute_binary"},
                         current.specification()["relationships"]["conditions"])
        self.assertIn("source_disclosure",
                      {row["attribute"] for row in current.package()["license.json"]["decisions"]})
        current.revise("redistribute_binary", "permit")
        self.assertIn("source_disclosure",
                      {row["attribute"] for row in current.specification()["decisions"]})
        current.revise("redistribute_binary", "conditional")
        self.assertIn("source_disclosure",
                      {row["attribute"] for row in current.package()["license.json"]["decisions"]})

    def test_conditional_termination_keeps_reinstatement_question_active(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:termination", "specify")
        current.answer("termination_for_breach", "conditional")
        current.answer("condition:termination_for_breach", "After an uncured violation")
        current.answer("reinstatement_after_cure", "permit")
        self.assertIn("reinstatement_after_cure",
                      {row["attribute"] for row in current.specification()["decisions"]})
        current.revise("termination_for_breach", "require")
        current.revise("termination_for_breach", "conditional")
        self.assertIn("reinstatement_after_cure",
                      {row["attribute"] for row in current.package()["license.json"]["decisions"]})

    def test_commercial_distribution_does_not_imply_commercial_operation(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("commercial_redistribution", "permit")
        self.assertNotIn("commercial-sharing",
                         {row["id"] for row in current.analyze()["issues"]})
        decisions = {row["attribute"]: row["decision"]
                     for row in current.package()["license.json"]["decisions"]}
        self.assertEqual(decisions["commercial_use"], "prohibit")
        self.assertEqual(decisions["commercial_redistribution"], "permit")

    def test_linked_preview_resolves_skipped_prerequisite_and_required_answer(self):
        combined = clause("combined", "Commercial use, redistribution and warranty.",
                          [("commercial_use", "permit"), ("commercial_redistribution", "permit"),
                           ("warranty", "require")], order=30)
        rule = {"id": "require-warranty-answer", "version": "1.0.0",
                "kind": "require_answer", "when": [{"attribute": "commercial_use", "decision": "permit"}],
                "question_ids": ["warranty"], "message": "Choose the warranty treatment.",
                "qualification": INTERACTION}
        current = session(extra_clauses=[combined], rules=[rule])
        current.answer("category:usage", "no_preference")
        current.answer("category:commercial", "specify")
        current.answer("category:warranty", "specify")
        current.answer("commercial_use", "permit")
        current.answer("commercial_redistribution", "permit")
        current.answer("warranty", "require")
        original = current.package()["LICENSE"]
        self.assertTrue(original)
        for key, value in (("commercial_use", "permit"), ("warranty", "require")):
            current.revise(key, "no_preference")
            before = current.checkpoint()
            question = current.next_question()
            self.assertEqual(question["kind"], "resolution")
            link, = question["linked_decisions"]
            self.assertEqual(link["attribute"], key)
            self.assertTrue(link["linked_to"])
            preview = current.preview_linked_decisions()
            self.assertEqual(preview["changes"], {key: value})
            self.assertEqual(current.checkpoint(), before)
            self.assertIsNone(current.package()["LICENSE"])
            current.apply_revisions(preview["changes"])
            self.assertEqual(current.package()["LICENSE"], original)

    def test_required_followup_can_reopen_skipped_category(self):
        rule = {"id": "require-warranty-answer", "version": "1.0.0",
                "kind": "require_answer", "when": [{"attribute": "usage", "decision": "permit"}],
                "question_ids": ["warranty"], "message": "Choose the warranty treatment.",
                "qualification": INTERACTION}
        current = session(rules=[rule])
        current.answer("category:warranty", "no_preference")
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        question = current.next_question()
        self.assertEqual(question["kind"], "resolution")
        self.assertEqual(question["question_ids"], ["category:warranty"])
        current.revise("category:warranty", "specify")
        self.assertEqual(current.next_question()["id"], "warranty")
        current.answer("warranty", "no_preference")
        resolution = current.next_question()
        self.assertEqual(resolution["kind"], "resolution")
        self.assertEqual(resolution["question_ids"], ["warranty", "usage"])
        self.assertNotIn("linked_decisions", resolution)
        self.assertIn("no preference", resolution["text"])
        current.revise("usage", "no_preference")
        self.assertFalse(any(issue.get("id") == "require-warranty-answer"
                             for issue in current.analyze()["issues"]))
        current.revise("usage", "permit")
        self.assertEqual(current.next_question(), resolution)
        self.assertTrue(any(issue.get("id") == "require-warranty-answer"
                            for issue in current.analyze()["issues"]))
        for category in current.categories:
            if category not in current.category_answers:
                current.answer(f"category:{category}", "no_preference")
        skipped = current.package()
        self.assertEqual(skipped["status"], "incomplete")
        self.assertIsNone(skipped["LICENSE"])
        current.revise("warranty", "explicit_absence")
        self.assertFalse(any(issue.get("id") == "require-warranty-answer"
                             for issue in current.analyze()["issues"]))

    def test_exception_links_follow_active_restrictions_without_guessing_from_text(self):
        from tools.generated_schema import validate_generated_package
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_bytes())
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "prohibit")
        current.answer("category:exceptions", "specify")
        current.answer("special_exception", "permit")
        key = "parameter:special_exception:affected_restriction"
        question = current.next_question()
        self.assertEqual(question["id"], key)
        self.assertEqual([row["reference"] for row in question["exception_targets"]],
                         ["attribute:commercial_use"])
        current.answer(key, "attribute:commercial_use")
        current.answer("parameter:special_exception:exception_scope", "During an evaluation")
        original = current.specification()
        self.assertEqual(original["relationships"]["exception_targets"],
                         {"special_exception": "commercial_use"})
        self.assertIn("exception-scope", {item["id"] for item in current.analyze()["risks"]})
        validate_generated_package(current.package(), root)
        for decision in ("permit", "no_preference"):
            current.revise("commercial_use", decision)
            self.assertEqual(current.next_question()["id"], key)
            self.assertIn("not an active", current.next_question()["reason"])
            package = current.package()
            self.assertNotIn("exception_targets", package["license.json"]["relationships"])
            self.assertTrue(any(issue.get("parameter") == "affected_restriction"
                                for issue in package["review.json"]["issues"]))
            self.assertIsNone(package["LICENSE"])
        current.revise("commercial_use", "prohibit")
        self.assertEqual(current.specification(), original)
        current.revise("category:commercial", "no_preference")
        self.assertEqual(current.next_question()["id"], key)
        current.revise(key, "the commercial use restriction")
        self.assertNotIn("exception_targets", current.specification()["relationships"])
        self.assertIn("unlinked-exception", {item["id"] for item in current.analyze()["risks"]})
        current.revise(key, "attribute:nonexistent")
        self.assertEqual(current.next_question()["id"], key)
        current.revise("special_exception", "explicit_absence")
        self.assertNotEqual(current.next_question()["id"], key)

    def test_question_dependencies_are_not_legal_conditions_or_remedies(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:modification", "specify")
        current.answer("modify_software", "permit")
        current.answer("share_modifications", "permit")
        current.answer("category:exceptions", "specify")
        current.answer("special_exception", "explicit_absence")
        current.answer("category:termination", "specify")
        current.answer("termination_for_breach", "explicit_absence")
        relationships = current.specification()["relationships"]
        self.assertIn("special_exception", relationships["explicit_omissions"])
        self.assertIn("termination_for_breach", relationships["explicit_omissions"])
        self.assertNotIn("special_exception", relationships["exceptions"])
        self.assertNotIn("termination_for_breach", relationships["remedies"])
        self.assertNotIn({"term": "share_modifications", "qualifies": "modify_software"},
                         relationships["conditions"])

    def test_malformed_question_ids_raise_input_errors(self):
        current = session()
        with self.assertRaisesRegex(GenerationError, "question ID"):
            current.answer(None, "permit")
        with self.assertRaisesRegex(GenerationError, "parameter question ID"):
            current.answer("parameter:commercial_use", 100)
        with self.assertRaisesRegex(GenerationError, "question ID"):
            current.remove(None)
        with self.assertRaisesRegex(GenerationError, "parameter question ID"):
            current.remove("parameter:commercial_use")

    def test_package_blocks_general_use_ban_with_competing_use_grant(self):
        terms = (
            AttributeDefinition(
                id="use_software", category="usage", complexity=1,
                question="May recipients use the software?",
                options=("permit", "prohibit", "no_preference")),
            AttributeDefinition(
                id="competing_product_use", category="usage", complexity=2,
                question="May recipients use it in a competing product?",
                options=("permit", "prohibit", "no_preference")),
        )
        catalog = library(extra_clauses=(
            clause("general-use-ban", "Synthetic general use ban.",
                   [("use_software", "prohibit")]),
            clause("competing-use-grant", "Synthetic competing use grant.",
                   [("competing_product_use", "permit")]),
        ))
        current = GenerationSession(terms, catalog, knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("use_software", "prohibit")
        current.answer("competing_product_use", "permit")
        package = current.package()
        self.assertEqual(package["status"], "incomplete")
        self.assertIsNone(package["LICENSE"])
        self.assertTrue(any(item["id"] == "use-competing-product"
                            for item in package["review.json"]["issues"]))

    def test_structural_conflict_is_targeted_and_revision_resolves_it(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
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

    def test_hosted_service_conflict_appears_in_review_and_revisions_clear_it(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:usage", "specify")
        current.answer("use_software", "prohibit")
        current.answer("category:hosted_service", "specify")
        current.answer("hosted_service_use", "permit")
        self.assertEqual(current.next_question()["question_ids"],
                         ["use_software", "hosted_service_use"])
        self.assertTrue(any(row["id"] == "use-hosted-service"
                            for row in current.package()["review.json"]["issues"]))
        current.revise("hosted_service_use", "no_preference")
        self.assertFalse(any(row["id"] == "use-hosted-service"
                             for row in current.analyze()["issues"]))
        current.revise("hosted_service_use", "permit")
        current.revise("use_software", "permit")
        self.assertFalse(any(row["id"] == "use-hosted-service"
                             for row in current.analyze()["issues"]))

    def test_detail_does_not_silently_supply_parent_condition(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        current.answer("commercial_revenue_threshold", "conditional",
                       parameters={"annual_revenue_usd": 100000,
                                   "measurement_period": "Previous twelve months"})
        self.assertEqual(current.next_question()["id"], "condition:commercial_use")
        self.assertTrue(any(row["kind"] == "ambiguous-condition"
                            and row["attribute"] == "commercial_use"
                            for row in current.analyze()["issues"]))
        current.answer("condition:commercial_use", "Only below the stated revenue limit")
        self.assertFalse(any(row["kind"] == "ambiguous-condition"
                             and row["attribute"] == "commercial_use"
                             for row in current.analyze()["issues"]))

    def test_sharing_modified_work_does_not_define_modification_condition(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:modification", "specify")
        current.answer("modify_software", "conditional")
        current.answer("share_modifications", "permit")
        self.assertEqual(current.next_question()["id"], "condition:modify_software")
        self.assertTrue(any(row["kind"] == "ambiguous-condition"
                            and row["attribute"] == "modify_software"
                            for row in current.analyze()["issues"]))
        self.assertEqual(next(row for row in current.specification()["decisions"]
                              if row["attribute"] == "modify_software")["parameters"], {})
        preview = current.package()
        self.assertEqual(preview["status"], "incomplete")
        self.assertTrue(any(row["kind"] == "ambiguous-condition"
                            and row["attribute"] == "modify_software"
                            for row in preview["review.json"]["issues"]))

    def test_fractional_revenue_threshold_matches_generated_schema(self):
        try:
            from tools.schema_check import validate_generated_package
        except ImportError:
            self.skipTest("jsonschema is not installed")
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:commercial", "specify")
        current.answer("commercial_use", "conditional")
        current.answer("commercial_revenue_threshold", "conditional",
                       parameters={"annual_revenue_usd": 1000.50,
                                   "measurement_period": "Previous twelve months"})
        package = current.package()
        validate_generated_package(package, root)
        self.assertEqual(next(row for row in package["license.json"]["decisions"]
                              if row["attribute"] == "commercial_revenue_threshold")
                         ["parameters"]["annual_revenue_usd"], 1000.50)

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
                current = GenerationSession(shared, unqualified_shipped_library(data),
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
                current.revise(parent, initial)
                current.answer(child, "no_preference")
                current.revise(parent, revised)
                self.assertNotIn(issue_id, {row["id"] for row in current.analyze()["issues"]})
                self.assertNotIn(child, current._effective_decisions())
                self.assertEqual(current.answers[child]["decision"], "no_preference")
                current.revise(parent, initial)
                self.assertEqual(current._effective_decisions()[child], "no_preference")

    def test_combined_copyright_grant_conflicts_with_denied_rights(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        for category, attribute, issue_id in (
                ("modification", "modify_software", "copyright-modification"),
                ("distribution", "redistribute_source", "copyright-source-sharing"),
                ("distribution", "redistribute_binary", "copyright-binary-sharing")):
            with self.subTest(attribute=attribute):
                current = GenerationSession(shared, unqualified_shipped_library(data),
                                            knowledge_revision=data["knowledge_revision"])
                current.answer("category:intellectual_property", "specify")
                current.answer("copyright_grant", "permit")
                current.answer(f"category:{category}", "specify")
                current.answer(attribute, "prohibit")
                self.assertIn(issue_id, {row["id"] for row in current.analyze()["issues"]})
                self.assertEqual(current.next_question()["kind"], "resolution")
                self.assertIn(issue_id, {row["id"] for row in current.package()["review.json"]["issues"]})
                current.revise(attribute, "no_preference")
                self.assertNotIn(issue_id, {row["id"] for row in current.analyze()["issues"]})

    def test_declining_combined_copyright_grant_does_not_infer_conflict(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        current.answer("category:intellectual_property", "specify")
        current.answer("copyright_grant", "prohibit")
        current.answer("category:usage", "specify")
        current.answer("use_software", "permit")
        self.assertFalse(any(row["id"].startswith("copyright-")
                             for row in current.analyze()["issues"]))
        current.answer("category:modification", "specify")
        current.answer("modify_software", "permit")
        self.assertIn("copyright-scope", {row["id"] for row in current.analyze()["risks"]})
        self.assertFalse(any(row["id"].startswith("copyright-")
                             for row in current.analyze()["issues"]))


class PackageProfileTests(unittest.TestCase):
    def test_package_preview_explains_only_new_risk_choices_without_confirmation(self):
        keys = ["warranty_disclaimer", "liability_limit"]
        defs = tuple(AttributeDefinition(k, k, "Include it?", 1, ("require", "no_preference"))
                     for k in keys)
        units = [clause(k.replace("_", "-"), k + ".", [(k, "require")], order=i)
                 for i, k in enumerate(keys, 1)]
        profile = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                       member_clause_ids=[unit["id"] for unit in units], message="Package.", question_ids=keys,
                       qualification=COMPOSITION)
        for covered in ([], keys[:1], keys):
            rules = [profile]
            if covered:
                rules.append(dict(id="confirm", kind="require_attestation", version="1.0.0",
                                  when=[dict(attribute=keys[0], decision="require")],
                                  message="Review limits.", question_ids=covered, qualification=COMPOSITION))
            data = dict(schema_version="1.0.0", knowledge_revision=REVISION, clauses=units, rules=rules)
            lib = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
            draft = GenerationSession(defs, lib, knowledge_revision=REVISION, allow_synthetic=True)
            before = draft.checkpoint()
            preview = draft.preview_package_decisions("profile")
            notices = [x for x in preview["risks"] if x["id"] == "package-risk-allocation"]
            self.assertEqual([x["question_ids"] for x in notices], [keys[len(covered):]] if covered != keys else [])
            self.assertEqual(draft.checkpoint(), before)
            if not covered:
                self.assertIn("offeror", notices[0]["message"])
                self.assertIn("recipient", notices[0]["message"])
                draft.apply_revisions({"category:" + keys[0]: "specify", keys[0]: "require"})
                preview = draft.preview_package_decisions("profile")
                self.assertEqual([x["question_ids"] for x in preview["risks"]
                                  if x["id"] == "package-risk-allocation"], [keys[1:]])

    def test_package_scopes_keep_confirmations_reachable_across_alternatives(self):
        scopes = {}

        class Scoped(ClauseLibrary):
            def _validate_rule(self, raw):
                row = super()._validate_rule(raw)
                row.update(profile_key="example", profile_entity_id="example", profile_version="1.0.0",
                           applicability={"activity": scopes[row["id"]]})
                return row

        units, rules = [], []
        for activity in ("internal", "evaluation"):
            grant = clause(activity + "-grant", "Use.", [("usage", "permit")], order=1)
            limits = clause(activity + "-limits", "Limits.", [("commercial_use", "permit")], order=2)
            for unit in (grant, limits):
                unit["applicability"] = {"activity": activity}
            units.extend([grant, limits])
            scopes[activity] = activity
            rules.append(dict(id=activity, kind="package_profile", version="1.0.0", when=[],
                              message="Complete package.", question_ids=["usage"],
                              member_clause_ids=[grant["id"], limits["id"]], qualification=COMPOSITION))
        rules.append(dict(id="confirm", kind="require_attestation", version="1.0.0",
                          when=[dict(attribute="usage", decision="permit")],
                          message="Confirm.", question_ids=["usage"], qualification=COMPOSITION))
        data = dict(schema_version="1.0.0", knowledge_revision=REVISION, clauses=units, rules=rules)
        scopes["confirm"] = "evaluation"
        from tools.generation_engine import offered_contexts, scope_package_guidance
        library = Scoped(data, selected_claims=SELECTED, synthetic=True)
        self.assertEqual(offered_contexts(library), [{"activity": "evaluation"}, {"activity": "internal"}])
        offered_contexts(library)[0].clear()
        self.assertEqual(offered_contexts(library)[0], {"activity": "evaluation"})
        contexts = [{"activity": name} for name in ("internal", "evaluation", "unrelated")]
        guidance = scope_package_guidance(library, contexts)
        self.assertEqual([row["context"] for row in guidance], contexts[:2])
        self.assertEqual([row["package_rule"] for row in guidance], ["internal", "evaluation"])
        for row in guidance:
            self.assertEqual(row["qualification"], COMPOSITION)
            self.assertEqual(row["message"], "Complete package.")
            self.assertEqual(len(row["rule_sha256"]), 64)
        scopes["confirm"] = "unrelated"
        with self.assertRaisesRegex(ClauseError, "confirmation scope conflicts"):
            Scoped(data, selected_claims=SELECTED, synthetic=True)
        scopes["confirm"] = "internal"
        scopes["evaluation"] = "internal"
        with self.assertRaisesRegex(ClauseError, "package scope conflicts"):
            Scoped(data, selected_claims=SELECTED, synthetic=True)

    def test_exact_package_cannot_offer_a_combined_grant_with_distribution_bans(self):
        choices = [("copyright_grant", "permit"), ("redistribute_source", "prohibit"),
                   ("redistribute_binary", "prohibit")]
        terms = tuple(AttributeDefinition(key, "rights", "Choose " + key, 1,
                                          ("permit", "prohibit", "no_preference")) for key, _ in choices)
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "limits"], message="Inspect the complete package.",
                    question_ids=[key for key, _ in choices], qualification=COMPOSITION)
        units = [clause("grant", "Allow distribution.", choices[:1], order=1),
                 clause("limits", "No distribution.", choices[1:], order=2)]
        library = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(terms, library, knowledge_revision=REVISION, allow_synthetic=True)
        before = session.checkpoint()
        with self.assertRaisesRegex(GenerationError, "source sharing.*binary sharing"):
            session.preview_package_decisions("profile")
        option, = session.package_choices()
        self.assertEqual(option["next_step"]["status"], "review")
        self.assertIn("Conflicting package choices", option["next_step"]["reason"])
        self.assertEqual(before, session.checkpoint())

    def test_package_preview_preserves_declared_intent_and_omits_optional_extensions(self):
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 clause("business", "Business.", [("commercial_use", "permit")], order=2),
                 clause("extra", "Extra.", [("commercial_redistribution", "permit")], order=3)]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "business"],
                    package_extensions=[["grant", "business", "extra"]],
                    message="Use the reviewed sequence.", question_ids=["usage", "commercial_use"],
                    qualification=COMPOSITION)
        library = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), library, knowledge_revision=REVISION, allow_synthetic=True)
        before = session.checkpoint()
        proposal = session.preview_package_decisions()
        self.assertEqual(proposal, session.preview_package_decisions("profile"))
        self.assertEqual(proposal["changes"], {"category:usage": "specify", "usage": "permit",
                                               "category:commercial": "specify", "commercial_use": "permit"})
        self.assertEqual(session.checkpoint(), before)
        with self.assertRaisesRegex(GenerationError, "Choose one"):
            session.preview_package_decisions("missing")
        session.answer("category:usage", "no_preference")
        with self.assertRaisesRegex(GenerationError, "category choice"):
            session.preview_package_decisions()
        session.revise("category:usage", "specify")
        session.answer("usage", "prohibit")
        before = session.checkpoint()
        with self.assertRaisesRegex(GenerationError, "existing answer"):
            session.preview_package_decisions()
        self.assertEqual(session.checkpoint(), before)
        session.revise("usage", "permit")
        proposal = session.preview_package_decisions()
        self.assertNotIn("usage", proposal["changes"])
        session.apply_revisions(proposal["changes"])
        self.assertNotIn("commercial_redistribution", session.answers)
        with self.assertRaisesRegex(GenerationError, "already recorded"):
            session.preview_package_decisions()

    def test_package_planning_leaves_included_permissions_unanswered(self):
        class LinkedFixture(ClauseLibrary):
            def _validate_clause(self, raw):
                row = super()._validate_clause(raw)
                if row["id"] == "grant":
                    row["inherent_permissions"] = {
                        "commercial_redistribution": {"attribute": "commercial_redistribution",
                                                      "requires": ["usage", "commercial_use"],
                                                      "message": "Included in this grant."}}
                return row

        units = [clause("grant", "Grant.", [("usage", "permit"), ("commercial_use", "permit"),
                                           ("commercial_redistribution", "permit")], order=1),
                 clause("risk", "Risk.", [("warranty", "require")], order=2)]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "risk"], message="Use the reviewed sequence.",
                    question_ids=["usage", "warranty"], qualification=COMPOSITION)
        catalog = LinkedFixture(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        preview = session.preview_package_decisions()
        self.assertEqual(preview["included_permissions"], ["commercial_redistribution"])
        from tools.licensing_cli import _package_permission_lines
        effect, = preview["permission_effects"]
        self.assertEqual(effect["attribute"], "commercial_redistribution")
        self.assertEqual(effect["requires"], ["usage", "commercial_use"])
        self.assertIsNone(effect["individual_answer"])
        self.assertEqual(effect["claim"], COMPOSITION)
        lines = _package_permission_lines(preview)
        self.assertIn("commercial_redistribution", lines[1])
        self.assertIn("Included in this grant.", lines[1])
        self.assertIn(f"[{COMPOSITION['id']}@{COMPOSITION['revision']}]", lines[1])
        self.assertEqual(_package_permission_lines({}), [])
        self.assertFalse(session.answers)
        self.assertNotIn("commercial_redistribution", preview["changes"])
        session.apply_revisions(preview["changes"])
        self.assertEqual(session.next_question()["id"], "commercial_redistribution")
        self.assertFalse(session.package().get("LICENSE"))

        # A changed scope must not turn a prior prohibition into a silent skip.
        other = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True,
                                  context={"material": "software", "activity": "use"})
        other.apply_revisions({"category:usage": "specify", "usage": "permit",
                               "category:commercial": "specify", "commercial_use": "permit",
                               "commercial_redistribution": "prohibit", "category:warranty": "no_preference"})
        other.revise_context({"material": "software"})
        before = other.checkpoint()
        with self.assertRaisesRegex(GenerationError, "grant includes"):
            other.preview_package_decisions()
        review = other.package_choices()[0]["next_step"]["joint_answer_review"]
        changes = {a["attribute"]: a["proposed"] for a in review["answers"]}
        self.assertEqual(changes["commercial_redistribution"], "permit")
        self.assertEqual(before, other.checkpoint())
        other.apply_revisions(changes)
        self.assertEqual([u["id"] for u in other.package()["provenance.json"]["clauses"]], ["grant", "risk"])

    def test_package_preview_can_plan_before_required_text_fields(self):
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 dict(clause("limit", "{{OFFEROR_NAME}} permits commercial use.",
                             [("commercial_use", "permit")], order=2), variables=["OFFEROR_NAME"])]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "limit"], message="Use the reviewed sequence.",
                    question_ids=["usage", "commercial_use"], qualification=COMPOSITION)
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        preview = session.preview_package_decisions()
        self.assertEqual(preview["member_clauses"], ["grant", "limit"])
        session.apply_revisions(preview["changes"])
        self.assertFalse(session.package().get("LICENSE"))

        units[1] = clause("limit", "Up to {{COMMERCIAL_USE_THRESHOLD}} units.",
                          [("commercial_use", "conditional")], order=2)
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        preview = session.preview_package_decisions()
        self.assertEqual(preview["next_question"]["id"], "parameter:commercial_use:threshold")
        session.apply_revisions(preview["changes"])
        self.assertFalse(session.package().get("LICENSE"))

    def test_core_preview_shows_only_triggered_declarations_without_accepting_them(self):
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 clause("commercial", "Terms.", [("commercial_use", "prohibit")], order=2)]
        rules = [dict(id="core", version="1.0.0", kind="package_profile", when=[],
                      member_clause_ids=["grant", "commercial"], message="Use both terms.",
                      question_ids=["usage", "commercial_use"], qualification=COMPOSITION)]
        for state in ("permit", "prohibit"):
            rules.append(dict(id="confirm-" + state, version="1.0.0", kind="require_attestation",
                              when=[dict(attribute="commercial_use", decision=state)],
                              message="Confirm " + state, question_ids=["commercial_use"],
                              qualification=COMPOSITION))
        library = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=rules), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), library, knowledge_revision=REVISION, allow_synthetic=True)
        before = session.checkpoint()
        choice, = session.package_choices()
        preview = session.preview_package_decisions()
        self.assertEqual(choice["required_confirmations"], preview["required_confirmations"])
        item, = preview["required_confirmations"]
        self.assertEqual(item["id"], "confirm-prohibit")
        self.assertEqual(item["claim"], COMPOSITION)
        self.assertNotIn("basis_sha256", item)
        self.assertEqual(session.checkpoint(), before)
        session.apply_revisions(preview["changes"])
        self.assertFalse(session.attestations)
        self.assertFalse(session.package()["LICENSE"])

    def test_competing_wordings_report_answer_differences_without_inferring_legal_conflict(self):
        units = [clause("one", "One.", [("usage", "permit"), ("commercial_use", "permit")]),
                 clause("two", "Two.", [("usage", "permit")], requires=["extra"]),
                 clause("extra", "Extra.", [("commercial_redistribution", "permit")])]
        lib = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                 clauses=units, rules=[]), selected_claims=SELECTED, synthetic=True)
        choices = {"usage": "permit", "commercial_use": "prohibit", "commercial_redistribution": "prohibit"}
        result = lib.compose(choices)
        self.assertFalse(result["text"])
        self.assertFalse(result["conflicts"])
        items = {row["attribute"]: row for row in result["unsupported"]}
        self.assertEqual(items["usage"]["different_answers"], ["commercial_redistribution", "commercial_use"])
        self.assertNotIn("different_answers", items["commercial_use"])
        for state in ("no_preference", None):
            proposed = dict(choices, commercial_use=state)
            if state is None:
                del proposed["commercial_use"]
            gap = next(r for r in lib.compose(proposed)["unsupported"] if r["attribute"] == "usage")
            self.assertNotIn("different_answers", gap)
            self.assertIn("depends on other answers", gap["reason"])

    def test_changed_scope_can_preview_reopening_skipped_category_without_erasing_limits(self):
        units = [clause("grant", "Run.", [("usage", "permit")], order=1),
                 clause("terms", "Business.", [("commercial_use", "permit")], order=2)]
        rule = dict(id="example", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "terms"], message="Review.",
                    question_ids=["usage", "commercial_use"], qualification=COMPOSITION)
        lib = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                 clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        for choice in ("prohibit", "explicit_absence"):
            draft = GenerationSession(definitions(), lib, knowledge_revision=REVISION, allow_synthetic=True,
                                      context={"material": "software", "activity": "use"})
            draft.apply_revisions({"category:usage": "specify", "usage": choice,
                                   "category:commercial": "no_preference"})
            draft.revise_context({"material": "software"})
            before = draft.checkpoint()
            step = draft.package_choices()[0]["next_step"]
            self.assertEqual(before, draft.checkpoint())
            if choice == "explicit_absence":
                self.assertIn("before relying on the package: usage.", step["reason"])
                self.assertNotIn("joint_answer_review", step)
                self.assertNotIn("answer_review", step)
                continue
            review = step["joint_answer_review"]
            changes = {a["attribute"]: a["proposed"] for a in review["answers"]}
            self.assertEqual(changes, {"category:commercial": "specify", "commercial_use": "permit",
                                       "usage": "permit"})
            from tools.licensing_cli import _checked_package_review, _package_review_command
            from tools.records import DataError
            command = _package_review_command(draft, draft.package_choices()[0]).split()[1:]
            self.assertEqual(_checked_package_review(draft, command, None)["changes"], changes)
            with self.assertRaisesRegex(DataError, "draft changed"):
                _checked_package_review(draft, [*command[:-1], "invalid"], None)
            self.assertEqual(before, draft.checkpoint())
            draft.apply_revisions(changes)
            with self.assertRaisesRegex(DataError, "draft changed"):
                _checked_package_review(draft, command, None)
            draft.answer("commercial_redistribution", "no_preference")
            draft.answer("category:warranty", "no_preference")
            self.assertEqual([u["id"] for u in draft.package()["provenance.json"]["clauses"]],
                             review["member_clauses"])

    def test_blocked_package_explains_only_replayed_answer_changes(self):
        units = [clause("grant", "Run.", [("usage", "permit")], order=1),
                 clause("terms", "Business.", [("commercial_use", "permit")], order=2)]
        rule = dict(id="example", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "terms"], message="Review.",
                    question_ids=["usage", "commercial_use"], qualification=COMPOSITION)
        lib = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                 clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        draft = GenerationSession(definitions(), lib, knowledge_revision=REVISION, allow_synthetic=True)
        draft.apply_revisions(draft.preview_package_decisions("example")["changes"])
        draft.answer("commercial_redistribution", "no_preference")
        draft.answer("category:warranty", "no_preference")
        draft.revise("usage", "prohibit")
        before = draft.checkpoint()
        self.assertIsNone(draft.package()["LICENSE"])
        step = draft.package_choices()[0]["next_step"]
        self.assertEqual(step["status"], "review")
        review = step["answer_review"]
        self.assertEqual((review["attribute"], review["current"], review["proposed"]),
                         ("usage", "prohibit", "permit"))
        self.assertEqual(before, draft.checkpoint())
        draft.revise("commercial_redistribution", "permit")
        before = draft.checkpoint()
        step = draft.package_choices()[0]["next_step"]
        self.assertNotIn("answer_review", step)
        joint = step["joint_answer_review"]
        changes = {a["attribute"]: a["proposed"] for a in joint["answers"]}
        self.assertEqual(changes, {"usage": "permit", "commercial_redistribution": "no_preference"})
        self.assertEqual(joint["member_clauses"], ["grant", "terms"])
        self.assertEqual(draft.preview_revisions(changes)["changes"], changes)
        self.assertEqual(before, draft.checkpoint())
        self.assertIsNone(draft.package()["LICENSE"])
        draft.revise("usage", "explicit_absence")
        self.assertNotIn("joint_answer_review", draft.package_choices()[0]["next_step"])
        draft.revise("usage", "permit")
        review = draft.package_choices()[0]["next_step"]["answer_review"]
        self.assertEqual((review["attribute"], review["proposed"]), ("commercial_redistribution", "no_preference"))
        draft.revise(review["attribute"], review["proposed"])
        self.assertEqual([u["id"] for u in draft.package()["provenance.json"]["clauses"]], review["member_clauses"])
        draft.revise("usage", "explicit_absence")
        self.assertNotIn("answer_review", draft.package_choices()[0]["next_step"])

    def test_core_replacement_lists_removed_terms_and_never_reopens_explicit_omissions(self):
        units, rules = [], []
        for name, state in (("business", "permit"), ("personal", "prohibit")):
            terms = [("commercial_use", state)]
            if name == "business":
                terms.append(("warranty", "require"))
            members = [name + "-grant", name + "-terms"]
            units.extend([clause(members[0], "Use.", [("usage", "permit")], order=1),
                          clause(members[1], state, terms, order=2)])
            rules.append(dict(id=name, version="1.0.0", kind="package_profile", when=[],
                              member_clause_ids=members, message="Check.",
                              question_ids=["usage", *[k for k, _ in terms]], qualification=COMPOSITION))
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=rules), selected_claims=SELECTED, synthetic=True)
        draft = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        draft.apply_revisions(draft.preview_package_decisions("business")["changes"])
        switch = draft.preview_package_switch("personal")
        self.assertEqual(switch["removed_expressions"], {"warranty": "require"})
        self.assertEqual(switch["changes"], {"warranty": "no_preference", "commercial_use": "prohibit"})
        draft.apply_revisions(switch["changes"])
        self.assertEqual(draft.preview_package_switch("business")["changes"]["warranty"], "require")
        draft.revise("warranty", "explicit_absence")
        before = draft.checkpoint()
        with self.assertRaises(GenerationError):
            draft.preview_package_switch("business")
        self.assertEqual(draft.checkpoint(), before)

    def test_core_choices_show_alternative_permissions_and_preserve_prior_decisions(self):
        units, rules = [], []
        for name, state in (("business", "permit"), ("personal", "prohibit")):
            members = [name + "-grant", name + "-terms"]
            units.extend([clause(members[0], "Use.", [("usage", "permit")], order=1),
                          clause(members[1], state, [("commercial_use", state)], order=2)])
            rules.append(dict(id=name, version="1.0.0", kind="package_profile", when=[],
                              member_clause_ids=members, message="Read the terms.",
                              question_ids=["usage", "commercial_use"], qualification=COMPOSITION))
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=rules[::-1]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        self.assertEqual(session.extension_choices(), [])
        before = session.checkpoint()
        choices = session.package_choices()
        self.assertEqual([row["package_rule"] for row in choices], ["business", "personal"])
        self.assertEqual([row["decisions"][1]["decision"] for row in choices], ["permit", "prohibit"])
        self.assertTrue(all(row["next_step"]["status"] == "preview" for row in choices))
        self.assertEqual(session.checkpoint(), before)
        for source, target in (("business", "personal"), ("personal", "business")):
            draft = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
            with self.assertRaises(GenerationError):
                draft.preview_package_switch(target)
            draft.apply_revisions(draft.preview_package_decisions(source)["changes"])
            snapshot = draft.checkpoint()
            old, new = ("permit", "prohibit") if source == "business" else ("prohibit", "permit")
            switch = draft.preview_package_switch(target)
            self.assertEqual(draft.checkpoint(), snapshot)
            self.assertEqual(switch["previous_package_rule"], source)
            self.assertEqual(switch["previous_decisions"], {"commercial_use": old})
            self.assertEqual(switch["changes"], {"commercial_use": new})
            self.assertEqual(switch["removed_expressions"], {})
            self.assertEqual(switch["member_clauses"], [target + "-grant", target + "-terms"])
            self.assertEqual(switch["replacement_templates"], {target + "-grant": "Use.", target + "-terms": new})
            draft.apply_revisions(switch["changes"])
            self.assertEqual(draft.preview_package_switch(source)["changes"], {"commercial_use": old})
        session.answer("category:commercial", "specify")
        session.answer("commercial_use", "prohibit")
        before = session.checkpoint()
        business, personal = session.package_choices()
        self.assertEqual(business["next_step"]["status"], "review")
        self.assertNotIn("switch_preview", business["next_step"])
        self.assertIn("commercial_use", business["next_step"]["reason"])
        self.assertEqual(personal["next_step"]["status"], "preview")
        self.assertEqual(session.checkpoint(), before)
        session.answer("category:usage", "specify")
        session.answer("usage", "prohibit")
        before = session.checkpoint()
        business, personal = session.package_choices()
        reason = business["next_step"]["reason"]
        self.assertIn("existing answers for commercial_use, usage", reason)
        self.assertIn("existing answer for usage", personal["next_step"]["reason"])
        self.assertNotIn("commercial_use", personal["next_step"]["reason"])
        with self.assertRaises(GenerationError) as error:
            session.preview_package_decisions("business")
        self.assertEqual(str(error.exception), reason)
        self.assertEqual(session.checkpoint(), before)

    def test_change_packages_with_exact_optional_terms_in_one_preview(self):
        units, rules = [], []
        for name, state in (("business", "permit"), ("personal", "prohibit")):
            members = [name + "-grant", name + "-terms"]
            risk = name + "-risk"
            units.extend([clause(members[0], "Use.", [("usage", "permit")], order=1),
                          clause(members[1], state, [("commercial_use", state)], order=2),
                          clause(risk, name + " risk.", [("warranty", "require")], order=3)])
            rules.append(dict(id=name, version="1.0.0", kind="package_profile", when=[],
                              member_clause_ids=members, package_extensions=[members + [risk]],
                              message="Read the terms.", question_ids=["usage", "commercial_use"],
                              qualification=COMPOSITION))
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=rules), selected_claims=SELECTED, synthetic=True)
        draft = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        draft.apply_revisions(draft.preview_package_decisions("business", extensions=["business-risk"])["changes"])
        before = draft.checkpoint()
        with self.assertRaisesRegex(GenerationError, "exact"):
            draft.preview_package_switch("personal", extensions=["business-risk"])
        bare = draft.preview_package_switch("personal")
        self.assertEqual(bare["removed_expressions"], {"warranty": "require"})
        self.assertEqual(bare["changes"]["warranty"], "no_preference")
        switch = draft.preview_package_switch("personal", extensions=["personal-risk"])
        for options, expected in ((draft.package_choices(), bare), (draft.extension_choices(), switch)):
            target, = [item for item in options if item["package_rule"] == "personal"]
            step = target["next_step"]
            self.assertEqual(step["status"], "review")
            for key in ("changes", "previous_package_rule", "previous_decisions", "removed_expressions",
                        "cleared_parameters", "cleared_declarations"):
                self.assertEqual(step["switch_preview"][key], expected[key])
        self.assertEqual(draft.checkpoint(), before)
        self.assertEqual(switch["previous_member_clauses"][-1], "business-risk")
        self.assertEqual(switch["changes"], {"commercial_use": "prohibit"})
        self.assertEqual(switch["extension_templates"], {"personal-risk": "personal risk."})
        draft.apply_revisions(switch["changes"])
        self.assertEqual(draft.preview_package_switch("business")["previous_member_clauses"],
                         switch["member_clauses"])

    def test_package_coverage_exposes_scope_limits_before_confirming(self):
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_package_coverage
        units = [clause("grant", "Trial only.", [("usage", "permit")], order=1),
                 clause("business", "Business.", [("commercial_use", "permit")], order=2),
                 clause("risk", "Risk.", [("warranty", "require")], order=3)]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "business"], package_extensions=[["grant", "business", "risk"]],
                    message="Use this sequence.", question_ids=["usage", "commercial_use"],
                    qualification=COMPOSITION)
        def check(key, topic, state, text):
            return dict(id=key, kind="require_attestation", version="1.0.0", qualification=COMPOSITION,
                        when=[dict(attribute=topic, decision=state)], question_ids=[topic], message=text)
        rules = [rule, check("duration", "usage", "permit", "End use before day 32?"),
                 check("extra", "warranty", "require", "Include the disclaimer?"),
                 check("other", "usage", "prohibit", "Unrelated restriction?")]
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=rules), selected_claims=SELECTED, synthetic=True)
        snapshot = KnowledgeSnapshot(REVISION, definitions(), (), "synthetic")
        session = GenerationSession(snapshot, catalog, allow_synthetic=True)
        choose = SelectionSession(snapshot)
        choose.answer("usage", "permit", strength="mandatory")
        before = session.state(), choose.checkpoint()
        coverage = session.package_coverage(choose)
        self.assertEqual([r["confirmation_ids"] for r in coverage["jointly_linked"]],
                         [["duration"], ["duration", "extra"]])
        self.assertEqual(coverage["confirmation_previews"]["duration"]["qualification"], COMPOSITION)
        text = _format_package_coverage(coverage)
        self.assertEqual(text.count("End use before day 32?"), 1)
        self.assertIn("Include the disclaimer?", text)
        self.assertNotIn("Unrelated restriction?", text)
        self.assertIn("Nothing has been confirmed", text)
        self.assertEqual((session.state(), choose.checkpoint()), before)

    def test_package_lists_check_mandatory_choices_against_the_whole_sequence(self):
        from tools.selection_engine import SelectionSession
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 clause("business", "Business.", [("commercial_use", "permit")], order=2),
                 clause("risk", "Risk.", [("warranty", "require")], order=3)]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "business"], package_extensions=[["grant", "business", "risk"]],
                    message="Use the reviewed sequence.", question_ids=["usage", "commercial_use"],
                    qualification=COMPOSITION)
        with self.assertRaisesRegex(ClauseError, "duplicate clause catalog ID"):
            ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                               clauses=units, rules=[dict(rule, id="risk")]),
                          selected_claims=SELECTED, synthetic=True)
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        snapshot = KnowledgeSnapshot(REVISION, definitions(), (), "synthetic")
        session = GenerationSession(snapshot, catalog, allow_synthetic=True)
        choose = SelectionSession(snapshot)
        choose.answer("usage", "prohibit", strength="mandatory")
        choose.answer("warranty", "require", strength="mandatory")
        before = session.checkpoint(), choose.checkpoint()
        from tools.licensing_cli import _format_package_coverage
        coverage = session.package_coverage(choose)
        self.assertEqual(coverage["sequences_checked"], 2)
        self.assertEqual(coverage["unlinked_in_scope"], [])
        self.assertEqual(coverage["jointly_linked"], [
            {"package_rule": "profile", "extensions": ["risk"],
             "different_label": ["usage"], "check_conditions": []}])
        self.assertIn("Different labels: usage", _format_package_coverage(coverage))
        scoped = SelectionSession(snapshot)
        scoped.answer("commercial_use", "conditional", conditions=["Internal only"], strength="mandatory")
        options = session.package_coverage(scoped)
        self.assertEqual(len(options["jointly_linked"]), 2)
        for item in options["jointly_linked"]:
            self.assertEqual(item["check_conditions"], ["commercial_use"])
            self.assertEqual(item["different_label"], [])
            self.assertEqual(item["conditional_decisions"], [{
                "attribute_id": "commercial_use", "requested": "conditional",
                "sources": [{"clause_id": "business", "decision": "permit", "included_permission": False}]}])
        self.assertEqual(_format_package_coverage(options).count(
            "commercial_use — requested conditional, proposed permit"), 2)
        other = SelectionSession(snapshot)
        self.assertIn("No mandatory", _format_package_coverage(session.package_coverage(other)))
        other.answer("commercial_use", "permit", strength="mandatory")
        other.answer("commercial_redistribution", "permit", strength="mandatory")
        gap = session.package_coverage(other)
        self.assertEqual(gap["unlinked_in_scope"], ["commercial_redistribution"])
        self.assertEqual(gap["jointly_linked"], [])
        self.assertIn("commercial_redistribution", _format_package_coverage(gap))
        split = dict(rule, package_extensions=[["grant", "business", "risk"], ["grant", "business", "share"]])
        share = clause("share", "Share.", [("commercial_redistribution", "permit")], order=4)
        separate = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                      clauses=[*units, share], rules=[split]), selected_claims=SELECTED, synthetic=True)
        other.answer("warranty", "require", strength="mandatory")
        split_session = GenerationSession(snapshot, separate, allow_synthetic=True)
        combined = split_session.package_coverage(other)
        self.assertEqual(combined["unlinked_in_scope"], [])
        self.assertEqual(combined["jointly_linked"], [])
        self.assertIn("no single sequence", _format_package_coverage(combined))
        valid = split_session.preview_package_decisions("profile", extensions=["risk"])
        split_session.review_package_selection(other, valid)
        for invalid in (
            dict(valid, member_clauses=["grant", "business", "risk", "share"]),
            dict(valid, member_clauses=["business", "grant", "risk"]),
            dict(valid, package_rule="other-profile"),
            dict(valid, member_clauses=["grant", "business", "unknown"]),
            {"member_clauses": ["grant", "business", "risk", "share"]},
            {},
        ):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(GenerationError, "package preview"):
                split_session.review_package_selection(other, invalid)
        with patch.object(separate, "_reuse_current", side_effect=lambda unit: unit["id"] != "risk"):
            with self.assertRaisesRegex(GenerationError, "package preview"):
                split_session.review_package_selection(other, valid)
        scoped_units = [*units[:2], dict(units[2], applicability={"material": "software"})]
        scoped_library = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                            clauses=scoped_units, rules=[rule]),
                                       selected_claims=SELECTED, synthetic=True)
        scoped_session = GenerationSession(snapshot, scoped_library, allow_synthetic=True,
                                           context={"material": "software"})
        saved = scoped_session.preview_package_decisions("profile", extensions=["risk"])
        scoped_session.review_package_selection(other, saved)
        scoped_session.revise_context({"material": "documentation"})
        with self.assertRaisesRegex(GenerationError, "package preview"):
            scoped_session.review_package_selection(other, saved)
        for listing, extras in ((session.package_choices, []), (session.extension_choices, ["risk"])):
            option, = listing(selection=choose)
            review = option.pop("package_selection_review")
            self.assertEqual([option], listing())
            preview = session.preview_package_decisions("profile", extensions=extras)
            self.assertEqual(review, session.review_package_selection(choose, preview))
            use, risk = review["mandatory"]
            self.assertEqual(use["status"], "different_label")
            self.assertEqual(use["sources"][0]["clause_id"], "grant")
            self.assertEqual(risk["status"], "same_label" if extras else "no_linked_decision")
        self.assertEqual(before, (session.checkpoint(), choose.checkpoint()))

    def test_switch_replaces_only_an_explicit_optional_answer_on_the_same_topic(self):
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 clause("business", "Business.", [("commercial_use", "permit")], order=2),
                 clause("risk", "Risk.", [("warranty", "require")], order=2),
                 clause("omit", "Omit.", [("warranty", "explicit_absence")], order=3)]
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "business"], package_extensions=[["grant", "business", "risk"], ["grant", "business", "omit"]],
                    message="Use the reviewed sequence.", question_ids=["usage", "commercial_use"], qualification=COMPOSITION)
        catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
        session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
        session.apply_revisions(session.preview_package_decisions("profile", extensions=["risk"])["changes"])
        session.answer("commercial_redistribution", "no_preference")
        for target, old, new in (("omit", "require", "explicit_absence"), ("risk", "explicit_absence", "require")):
            before = session.checkpoint()
            with self.assertRaisesRegex(GenerationError, "existing answer"):
                session.preview_package_decisions("profile", extensions=[target], revisit_skips=True)
            preview = session.preview_package_switch("profile", extensions=[target])
            self.assertEqual(preview["previous_decisions"], {"warranty": old})
            self.assertEqual(preview["withdrawn_decisions"], {})
            self.assertEqual(preview["changes"], {"warranty": new})
            option = next(o for o in session.extension_choices() if o["extensions"] == [target])
            self.assertEqual(option["next_step"]["switch_preview"]["previous_decisions"], {"warranty": old})
            self.assertEqual(session.checkpoint(), before)
            session.apply_revisions(preview["changes"])
            self.assertEqual(session.package()["LICENSE"].strip().splitlines()[-1], target.capitalize() + ".")

    def test_extension_previews_use_only_exact_available_sequences(self):
        units = [clause("grant", "Grant.", [("usage", "permit")], order=1),
                 clause("business", "Business.", [("commercial_use", "permit")], order=2),
                 clause("share", "Share.", [("commercial_redistribution", "permit")], order=3),
                 clause("risk", "Risk.", [("warranty", "require")], order=4)]
        core = ["grant", "business"]
        for joint in (False, True):
            extras = [("share",), ("risk",)]
            if joint:
                extras.append(("share", "risk"))
            rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                        member_clause_ids=core, package_extensions=[core + list(keys) for keys in extras],
                        message="Use the reviewed sequence.", question_ids=["usage", "commercial_use"],
                        qualification=COMPOSITION)
            catalog = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                         clauses=units, rules=[rule]), selected_claims=SELECTED, synthetic=True)
            session = GenerationSession(definitions(), catalog, knowledge_revision=REVISION, allow_synthetic=True)
            before = session.checkpoint()
            self.assertEqual(session.package_extensions(), [("profile", keys) for keys in sorted(extras)])
            listed = session.extension_choices()
            self.assertEqual([(r["package_rule"], tuple(r["extensions"])) for r in listed],
                             session.package_extensions())
            for row in listed:
                self.assertEqual(row["next_step"]["status"], "preview")
                self.assertEqual(row["next_step"]["reopened"], [])
                self.assertEqual([item["clause_id"] for item in row["decisions"]], row["extensions"])
                for item in row["decisions"]:
                    self.assertEqual(item["question"], session.by_id[item["attribute"]].question)
                    self.assertFalse(item["inherent"])
                    self.assertTrue(item["label"])
            with patch.object(catalog, "_reuse_current", side_effect=lambda row: row["id"] != "share"):
                self.assertEqual(session.package_extensions(), [("profile", ("risk",))])
                self.assertEqual([r["extensions"] for r in session.extension_choices()], [["risk"]])
                with self.assertRaisesRegex(GenerationError, "exact"):
                    session.preview_package_decisions("profile", extensions=["share"])
            for keys in (["risk", "share"], ["share", "share"], ["grant"], "share", ["unknown"]):
                with self.assertRaisesRegex(GenerationError, "exact"):
                    session.preview_package_decisions("profile", extensions=keys)
            if not joint:
                with self.assertRaisesRegex(GenerationError, "exact"):
                    session.preview_package_decisions("profile", extensions=["share", "risk"])
            for keys in extras:
                preview = session.preview_package_decisions("profile", extensions=keys)
                self.assertEqual(preview["member_clauses"], core + list(keys))
                self.assertEqual(preview["core_templates"],
                                 {key: catalog.clauses[key]["text"] for key in core})
                self.assertEqual(preview["extension_templates"], {key: key.title() + "." for key in keys})
                self.assertEqual("commercial_redistribution" in preview["changes"], "share" in keys)
                self.assertEqual("warranty" in preview["changes"], "risk" in keys)
            self.assertEqual(session.checkpoint(), before)
            session.apply_revisions(session.preview_package_decisions()["changes"])
            proposal = session.preview_package_decisions("profile", extensions=["share"])
            self.assertEqual(proposal["changes"], {"commercial_redistribution": "permit"})
            with self.assertRaisesRegex(GenerationError, "requires an extension"):
                session.preview_package_decisions("profile", revisit_skips=True)
            session.answer("category:warranty", "no_preference")
            skipped = session.checkpoint()
            def risk_step():
                return next(r["next_step"] for r in session.extension_choices()
                            if r["extensions"] == ["risk"])
            self.assertEqual(risk_step()["status"], "revisit_skips")
            self.assertEqual(risk_step()["reopened"], ["category:warranty"])
            with self.assertRaisesRegex(GenerationError, "category choice"):
                session.preview_package_decisions("profile", extensions=["risk"])
            reopen = session.preview_package_decisions("profile", extensions=["risk"], revisit_skips=True)
            self.assertEqual(reopen["changes"], {"category:warranty": "specify", "warranty": "require"})
            self.assertEqual(session.checkpoint(), skipped)
            session.answer("category:warranty", "explicit_absence")
            self.assertEqual(risk_step()["status"], "review")
            self.assertIn("category choice", risk_step()["reason"])
            with self.assertRaisesRegex(GenerationError, "category choice"):
                session.preview_package_decisions("profile", extensions=["risk"], revisit_skips=True)
            session.apply_revisions({"category:warranty": "specify", "warranty": "no_preference"})
            with self.assertRaisesRegex(GenerationError, "existing answer"):
                session.preview_package_decisions("profile", extensions=["risk"])
            reopen = session.preview_package_decisions("profile", extensions=["risk"], revisit_skips=True)
            self.assertEqual(reopen["changes"], {"warranty": "require"})
            # An existing choice may force a different reviewed combination
            # or one that has never been approved. Neither is this preview.
            session.apply_revisions({"category:warranty": "specify", "warranty": "require"})
            saved = session.checkpoint()
            step = next(r["next_step"] for r in session.extension_choices() if r["extensions"] == ["share"])
            self.assertEqual(step["outside_extension"], [{"attribute": "warranty", "decision": "require"}])
            switch = session.preview_package_switch("profile", extensions=["share"])
            self.assertEqual(step["switch_preview"]["withdrawn_decisions"], {"warranty": "require"})
            self.assertEqual(switch["previous_extensions"], ["risk"])
            self.assertEqual(switch["withdrawn_decisions"], {"warranty": "require"})
            self.assertEqual(switch["changes"], {"warranty": "no_preference",
                                                 "commercial_redistribution": "permit"})
            self.assertEqual(switch["member_clauses"], core + ["share"])
            self.assertEqual(session.preview_package_switch("profile")["changes"],
                             {"warranty": "no_preference"})
            with self.assertRaisesRegex(GenerationError, "No optional"):
                session.preview_package_switch("profile", extensions=["risk"])
            with self.assertRaisesRegex(GenerationError, "exact"):
                session.preview_package_switch("profile", extensions=["unknown"])
            self.assertEqual(session.checkpoint(), saved)
            self.assertEqual(step.get("combined_options", []), [
                {"extensions": ["share", "risk"], "status": "preview"}] if joint else [])
            self.assertEqual(session.checkpoint(), saved)
            with self.assertRaisesRegex(GenerationError, "exact package sequence"):
                session.preview_package_decisions("profile", extensions=["share"])
            self.assertEqual(session.checkpoint(), saved)
            if joint:
                combined = session.preview_package_decisions("profile", extensions=["share", "risk"])
                self.assertEqual(combined["changes"], {"commercial_redistribution": "permit"})
            session.apply_revisions({"commercial_redistribution": "prohibit"})
            with self.assertRaisesRegex(GenerationError, "existing answer"):
                session.preview_package_decisions("profile", extensions=["share"])
            with self.assertRaisesRegex(GenerationError, "existing answer"):
                session.preview_package_decisions("profile", extensions=["share"], revisit_skips=True)

    def test_overlapping_core_decisions_require_the_exact_reviewed_sequence(self):
        grant = clause("grant", "Grant.", [("usage", "permit")], order=1)
        scope = clause("scope", "Scope.", [("usage", "permit")], order=2)
        extra = clause("extra", "Optional.", [("usage", "permit")], order=3)
        rule = dict(id="profile", version="1.0.0", kind="package_profile", when=[],
                    member_clause_ids=["grant", "scope"],
                    package_extensions=[["grant", "scope", "extra"]],
                    message="Use the reviewed sequence.", question_ids=["usage"],
                    qualification=COMPOSITION)

        def generate(units, rules):
            data = dict(schema_version="1.0.0", knowledge_revision=REVISION,
                        clauses=units, rules=rules)
            lib = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
            draft = GenerationSession((definitions()[0],), lib, knowledge_revision=REVISION,
                                      allow_synthetic=True)
            draft.answer("category:usage", "specify")
            draft.answer("usage", "permit")
            return draft.package()

        for units in ([grant, scope, extra], [extra, scope, grant]):
            result = generate(units, [rule])
            self.assertEqual(result["LICENSE"], "Grant.\n\nScope.\n")
            self.assertEqual([c["id"] for c in result["provenance.json"]["clauses"]],
                             ["grant", "scope"])
        # A core member can itself be governed by a second package rule.
        other = dict(rule, id="other", member_clause_ids=["scope", "extra"])
        del other["package_extensions"]
        self.assertIsNone(generate([grant, scope, extra], [rule, other])["LICENSE"])
        outside = dict(scope, applicability={"jurisdiction": "zone-a"})
        self.assertIsNone(generate([grant, outside, extra], [rule])["LICENSE"])
        limited = dict(scope, excludes=["grant"])
        base_rule = {key: value for key, value in rule.items() if key != "package_extensions"}
        self.assertIsNone(generate([grant, limited], [base_rule])["LICENSE"])
        detail = clause("scope", "Applies to {{AREA}}.", [("usage", "permit")], order=2)
        detail["variables"] = ["AREA"]
        detail["variable_contracts"] = {"AREA": {"kind": "enum", "values": ["X"]}}
        data = dict(schema_version="1.0.0", knowledge_revision=REVISION,
                    clauses=[grant, detail, extra], rules=[rule])
        lib = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        draft = GenerationSession((definitions()[0],), lib, knowledge_revision=REVISION,
                                  allow_synthetic=True)
        draft.answer("category:usage", "specify")
        draft.answer("usage", "permit")
        self.assertEqual(draft.next_question()["id"], "variable:AREA")
        self.assertIsNone(draft.package()["LICENSE"])
        draft.answer("variable:AREA", "X")
        self.assertEqual(draft.package()["LICENSE"], "Grant.\n\nApplies to X.\n")

    def test_confirmation_cannot_follow_a_revised_package(self):
        definition = AttributeDefinition(
            id="grant", category="usage", question="Grant?", complexity=1,
            options=("require", "no_preference"))

        risk = AttributeDefinition(
            id="risk", category="usage", question="Risk?", complexity=1,
            options=("require", "no_preference"))

        def prepare(unit_version, rule_version, *, rule_ref=COMPOSITION, meaning_ref=MEANING,
                    inventory=SELECTED, entities=()):
            unit = clause("grant", "Synthetic grant.", [("grant", "require")], order=1)
            unit["version"] = unit_version
            unit["qualifications"]["meaning"] = meaning_ref
            profile = dict(id="profile", version=rule_version, kind="package_profile",
                           when=[], member_clause_ids=["grant", "risk"], message="Use this grant.",
                           question_ids=["grant"], qualification=COMPOSITION)
            authority = dict(id="authority", version="1.0.0", kind="require_attestation",
                             when=[dict(attribute="grant", decision="require")],
                             message="Confirm title.", question_ids=["grant"],
                             qualification=rule_ref)
            data = dict(schema_version="1.0.0", knowledge_revision=REVISION,
                        clauses=[unit, clause("risk", "Risk.", [("risk", "require")], order=2)],
                        rules=[profile, authority], equivalences=[])
            library = ClauseLibrary(data, selected_claims=inventory, eligible_entities=entities, synthetic=True)
            session = GenerationSession((definition, risk), library, knowledge_revision=REVISION,
                                        allow_synthetic=True)
            session.answer("category:usage", "specify")
            session.answer("grant", "require")
            link, = session.next_question()["wording_links"]
            self.assertEqual((link["attribute"], link["decision"]), ("risk", "require"))
            session.answer("risk", "require")
            return session

        prior = prepare("1.0.0", "1.0.0")
        basis = prior.next_question()["basis_sha256"]
        reordered = prepare("1.0.0", "1.0.0", inventory=SELECTED[::-1])
        self.assertEqual(reordered.next_question()["basis_sha256"], basis)
        with self.assertRaises(AttributeError):
            reordered.library.confirmation_digest = "0" * 64
        for change in (dict(rule_ref=INTERACTION), dict(meaning_ref=INTERACTION),
                       dict(entities=[{"id": "synthetic-owner", "name": "Different inventory"}]),
                       dict(inventory=[dict(MEANING, value="Revised evidence"), *SELECTED[1:]])):
            with self.subTest(change=change):
                other = prepare("1.0.0", "1.0.0", **change)
                question = other.next_question()
                self.assertEqual(question["text"], prior.next_question()["text"])
                with self.assertRaisesRegex(GenerationError, "basis changed"):
                    other.answer("attestation:authority", "confirm", basis_sha256=basis)
                self.assertFalse(other.attestations)
                self.assertIsNone(other.package()["LICENSE"])
                other.answer("attestation:authority", "confirm", basis_sha256=question["basis_sha256"])
                self.assertIsNotNone(other.package()["LICENSE"])
        prior.answer("attestation:authority", "confirm", basis_sha256=basis)
        self.assertEqual(prior.history[-1]["basis_sha256"], basis)
        self.assertIsNotNone(prior.package()["LICENSE"])
        self.assertIn("Confirm title.\n  Confirmed.", prior.package()["summary.txt"])
        confirmed = prior.package()
        for fault in ("summary", "removed", "basis", "rule"):
            with self.subTest(fault=fault):
                changed_preview = prior.package()
                if fault == "summary":
                    changed_preview["summary.txt"] += "Unreviewed change.\n"
                elif fault == "removed":
                    del changed_preview["license.json"]["attestations"]
                elif fault == "basis":
                    changed_preview["license.json"]["attestations"][0]["basis_sha256"] = "0" * 64
                else:
                    changed_preview["provenance.json"]["composition_rules"] = []
                with self.assertRaises(DataError):
                    prior._package_files(changed_preview, allow_synthetic=True)
        same = prior.state()
        self.assertEqual(prior.revise_context(dict(prior.context))["cleared_answers"], [])
        self.assertEqual(prior.state(), same)
        changed = prior.revise_context({"material": "other"})
        self.assertEqual(changed["cleared_answers"], ["attestation:authority"])
        self.assertFalse(prior.attestation_basis)
        prior.revise_context(same["context"])
        self.assertIsNone(prior.package()["LICENSE"])
        self.assertEqual(prior.next_question()["id"], "attestation:authority")
        prior.revise("attestation:authority", "cannot_confirm")
        with self.assertRaises(DataError):
            prior._package_files(confirmed, allow_synthetic=True)
        self.assertIn("Confirm title.\n  Unable to confirm.", prior.package()["summary.txt"])
        prior.revise("attestation:authority", "confirm")
        for versions in (("2.0.0", "1.0.0"), ("1.0.0", "2.0.0")):
            current = prepare(*versions)
            question = current.next_question()
            self.assertNotEqual(question["basis_sha256"], basis)
            before = current.state()
            with self.assertRaisesRegex(GenerationError, "basis changed"):
                current.revise("attestation:authority", "confirm", basis_sha256=basis)
            self.assertEqual(current.state(), before)
            self.assertEqual(current.attestations, {})
            current.attestations.update(prior.attestations)
            current.attestation_basis.update(prior.attestation_basis)
            self.assertIsNone(current.package()["LICENSE"], versions)
            self.assertNotIn("Confirm title.", current.package()["summary.txt"])
            self.assertEqual(current.next_question()["id"], "attestation:authority")
            current.revise("attestation:authority", "confirm", basis_sha256=question["basis_sha256"])
            self.assertIsNotNone(current.package()["LICENSE"])
            self.assertEqual(current.package()["LICENSE"], confirmed["LICENSE"])
            with TemporaryDirectory() as folder:
                # The temporary root can itself be a link on macOS. Exercise
                # the package digest against the real directory we created.
                target = Path(folder).resolve(strict=True) / "draft.zip"
                reviewed = prior.install_archive(target, allow_synthetic=True, dry_run=True)
                with self.assertRaisesRegex(GenerationError, "reviewed SHA-256"):
                    current.install_archive(target, allow_synthetic=True,
                                            expected_sha256=reviewed["sha256"])
                self.assertEqual(list(Path(folder).iterdir()), [])
                fresh = current.install_archive(target, allow_synthetic=True, dry_run=True)
                self.assertNotEqual(fresh["sha256"], reviewed["sha256"])
                current.install_archive(target, allow_synthetic=True, expected_sha256=fresh["sha256"])
                self.assertEqual(target.read_bytes(), current.package_archive(allow_synthetic=True))


    def test_exact_extensions_never_imply_their_union_or_replace_the_core(self):
        keys = ["grant", "risk", "credit", "changes", "coverage"]
        definitions = tuple(AttributeDefinition(
            id=k, category="usage", question=k, complexity=1,
            options=("require", "no_preference")) for k in keys)
        clauses = [clause(k, f"Synthetic {k}.", [(k, "require")], order=i + 1)
                   for i, k in enumerate(keys)]
        core = ["grant", "risk", "coverage"]
        credit = ["grant", "risk", "credit", "coverage"]
        changes = ["grant", "risk", "changes", "coverage"]
        rule = {"id": "whole-package", "version": "1.0.0",
                "kind": "package_profile", "when": [], "member_clause_ids": core,
                "message": "Select an assessed package.", "question_ids": keys,
                "qualification": COMPOSITION}

        def build(extensions, units=clauses):
            data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                    "clauses": units, "rules": [{**rule, "package_extensions": extensions}],
                    "equivalences": []}
            return ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

        # A second candidate matches the same attribute first but is not
        # part of a reviewed sequence. Search must backtrack to the right one.
        early = clause("aaa", "Not in this package.", [("credit", "require")],
                       requires=["grant"], order=1)
        lib = build([credit, changes], [early, *clauses])
        for bits in product([False, True], repeat=len(keys)):
            chosen = [k for k, use in zip(keys, bits) if use]
            session = GenerationSession(definitions, lib, knowledge_revision=REVISION,
                                        allow_synthetic=True)
            session.answer("category:usage", "specify")
            for k in keys:
                session.answer(k, "require" if k in chosen else "no_preference")
            result = session.package()
            permitted = chosen in [core, credit, changes]
            self.assertEqual(result["LICENSE"] is not None, permitted, chosen)
            if chosen == keys:
                question = session.next_question()
                self.assertEqual(question["question_ids"], ["changes", "credit"])
                self.assertNotIn("linked_decisions", question)
            if chosen == ["grant"]:
                self.assertEqual(session.next_question()["question_ids"], ["coverage", "risk"])
            if permitted:
                self.assertEqual([r["id"] for r in result["provenance.json"]["clauses"]],
                                 chosen)
        self.assertNotEqual(lib.rules[0]["rule_sha256"],
                            build([credit, changes, keys]).rules[0]["rule_sha256"])
        for malformed in ([], None, [core], [credit, credit], [credit[:-1]],
                          [list(reversed(credit))], [credit + ["missing"]], [credit + ["grant"]]):
            with self.assertRaises(ClauseError):
                build(malformed)
        for field, target in (("requires", "changes"), ("excludes", "grant")):
            with self.assertRaises(ClauseError):
                build([credit], [{**c, field: [target]} if c["id"] == "credit" else c
                                 for c in clauses])

    def test_claim_bound_package_requires_exact_units_in_order(self):
        definitions = tuple(AttributeDefinition(
            id=identifier, category=category, question=identifier,
            complexity=1, options=(decision, "no_preference"))
            for identifier, category, decision in (
                ("use", "usage", "permit"),
                ("warranty", "warranty", "require"),
                ("coverage", "distribution", "require")))
        clauses = [
            clause("grant", "Synthetic grant.", [("use", "permit")], order=1),
            clause("risk", "Synthetic risk.", [("warranty", "require")], order=2),
            clause("coverage", "Synthetic coverage.", [("coverage", "require")], order=3),
        ]
        rule = {"id": "whole-package", "version": "1.0.0",
                "kind": "package_profile", "when": [],
                "member_clause_ids": ["grant", "risk", "coverage"],
                "message": "All three qualified units are required together.",
                "question_ids": ["use", "warranty", "coverage"],
                "qualification": COMPOSITION}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": clauses, "rules": [rule], "equivalences": []}
        library = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

        def new_session():
            return GenerationSession(definitions, library,
                                     knowledge_revision=REVISION, allow_synthetic=True)

        partial = new_session()
        partial.answer("category:usage", "specify")
        partial.answer("use", "permit")
        partial.answer("category:warranty", "no_preference")
        partial.answer("category:distribution", "no_preference")
        named = clause("grant", "Synthetic grant by {{OWNER}}.", [("use", "permit")], order=1)
        named["variables"] = ["OWNER"]
        scoped = ClauseLibrary({**data, "clauses": [named, *clauses[1:]]},
                               selected_claims=SELECTED, synthetic=True)
        guarded = GenerationSession(definitions, scoped, knowledge_revision=REVISION, allow_synthetic=True)
        guarded.answer("category:usage", "specify")
        guarded.answer("use", "permit")
        guarded.answer("category:warranty", "no_preference")
        guarded.answer("category:distribution", "no_preference")
        self.assertEqual(guarded.next_question()["kind"], "unsupported")
        self.assertEqual(guarded.next_question()["question_ids"], ["category:distribution", "category:warranty"])
        refused = guarded.package()
        self.assertIsNone(refused["LICENSE"])
        self.assertEqual(refused["provenance.json"]["clauses"], [])
        self.assertEqual(refused["review.json"]["unsupported_provisions"][0]["candidate_clause_ids"], ["grant"])
        for category, key in (("warranty", "warranty"), ("distribution", "coverage")):
            guarded.revise("category:" + category, "specify")
            guarded.answer(key, "require")
        self.assertEqual(guarded.next_question()["id"], "variable:OWNER")
        with patch.object(scoped, "unresolved_rules", return_value=[{
                "id": "review", "missing_context": ["jurisdiction"], "question_ids": ["use"]}]):
            blocked = guarded.next_question()
            self.assertEqual(blocked["kind"], "unsupported")
            self.assertEqual(blocked["missing_context"], ["jurisdiction"])
            self.assertEqual(blocked["question_ids"], ["use"])
        guarded.answer("variable:OWNER", "Author")
        self.assertIn("Synthetic grant by Author.", guarded.package()["LICENSE"])
        preview = partial.package()
        self.assertEqual(preview["status"], "unsupported")
        self.assertIsNone(preview["LICENSE"])
        self.assertEqual(preview["review.json"]["unsupported_provisions"][0]["kind"],
                         "incomplete-package-profile")
        before = partial.specification()
        question = partial.next_question()
        self.assertEqual(question["question_ids"], ["category:distribution", "category:warranty"])
        self.assertEqual([(item["attribute"], item["decision"])
                          for item in question["linked_decisions"]],
                         [("coverage", "require"), ("warranty", "require")])
        self.assertEqual(partial.specification(), before)
        self.assertEqual(preview["review.json"]["unsupported_provisions"][0]["question_ids"],
                         question["question_ids"])
        partial.revise("category:warranty", "specify")
        partial.answer("warranty", "require")
        self.assertEqual(partial.next_question()["question_ids"], ["category:distribution"])
        partial.revise("category:distribution", "specify")
        partial.answer("coverage", "require")
        self.assertEqual(partial.package()["status"], "synthetic-test-only")

        complete = new_session()
        for category, attribute, decision in (
                ("usage", "use", "permit"),
                ("warranty", "warranty", "require"),
                ("distribution", "coverage", "require")):
            complete.answer(f"category:{category}", "specify")
            complete.answer(attribute, decision)
        package = complete.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual([row["id"] for row in package["provenance.json"]["clauses"]],
                         ["grant", "risk", "coverage"])
        self.assertEqual([row["id"] for row in package["provenance.json"]["composition_rules"]],
                         ["whole-package"])

        # A selected member cannot escape the package requirement when a
        # caller requests a scope outside the rule's qualified scope.
        object.__setattr__(library, "rules", ({**library.rules[0],
                                               "selected_scope": {"representation": "source"}},))
        matched, unresolved, uncovered = library.package_profile_rules(
            ["grant"], context={"representation": "binary"})
        self.assertEqual((matched, unresolved, uncovered), ([], [], ["grant"]))

        malformed = dict(data)
        malformed["rules"] = [{**rule, "member_clause_ids": ["risk", "grant", "coverage"]}]
        with self.assertRaisesRegex(ClauseError, "renderer order"):
            ClauseLibrary(malformed, selected_claims=SELECTED, synthetic=True)


class ClauseTests(unittest.TestCase):
    def test_missing_fields_describe_one_compatible_path_only(self):
        one = clause("single", "Grant by {{OWNER}}.", [("usage", "permit")], order=2)
        one["variables"] = ["OWNER"]
        two = clause("double", "{{FIRST}} and {{SECOND}}.", [("usage", "permit")], order=1)
        two["variables"] = ["FIRST", "SECOND"]
        catalog = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                                 "clauses": [two, one], "rules": []},
                                selected_claims=SELECTED, synthetic=True)
        choice = {"usage": "permit"}
        self.assertEqual(catalog.compose(choice)["unsupported"][0]["variables"], ["OWNER"])
        self.assertEqual(catalog.compose(choice, variables={"OWNER": "Sam"})["text"], "Grant by Sam.\n")
        self.assertEqual(catalog.compose(choice, variables={"FIRST": "A", "SECOND": "B"})["text"], "A and B.\n")

    def test_clause_and_rule_fingerprint_inputs_require_arrays(self):
        record = clause("array-binding", "{{COMMERCIAL_USE_THRESHOLD}} synthetic units.",
                        [("commercial_use", "conditional")], requires=["usage-grant"])
        base = clause("usage-grant", "Recipients may run this synthetic work.",
                      [("usage", "permit")])
        for field, replacement, message in (
                ("requires", {"usage-grant": "unreviewed"}, "dependencies must be JSON arrays"),
                ("excludes", {"usage-grant": "unreviewed"}, "dependencies must be JSON arrays"),
                ("variables", {"COMMERCIAL_USE_THRESHOLD": "unreviewed"},
                 "variables must be a JSON array")):
            altered = {**record, field: replacement}
            with self.subTest(field=field), self.assertRaisesRegex(ClauseError, message):
                ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                               "clauses": [base, altered], "rules": [], "equivalences": []},
                              selected_claims=SELECTED, synthetic=True)
        rule = {"id": "array-rule", "version": "1.0.0", "kind": "risk",
                "when": [{"attribute": "usage", "decision": "permit"}],
                "message": "Review the choice.",
                "question_ids": {"usage": "unreviewed"},
                "qualification": INTERACTION}
        with self.assertRaisesRegex(ClauseError, "question IDs must be a JSON array"):
            library(rules=[rule])

    def test_withheld_draft_has_no_license_digest(self):
        current = session()
        current.answer("category:commercial", "no_preference")
        current.answer("category:warranty", "no_preference")
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        composition = current._compose({"usage": "permit"})
        self.assertIsNotNone(composition["text"])
        composition["unsupported"].append({
            "kind": "unresolved-rule-context", "rule_id": "scoped-rule",
            "missing_context": ["jurisdiction"],
            "reason": "The selected composition rule needs jurisdiction context."})
        with patch.object(current, "_compose", return_value=composition):
            package = current.package()
        self.assertEqual(package["status"], "unsupported")
        self.assertIsNone(package["LICENSE"])
        self.assertIsNone(package["provenance.json"]["license_sha256"])

    def test_search_can_use_two_compatible_clauses_for_distinct_parameters(self):
        first = clause("first-detail", "First {{FIRST}}.", [("usage", "permit")], order=1)
        second = clause("second-detail", "Second {{SECOND}}.", [("usage", "permit")], order=2)
        first["variables"] = ["FIRST"]
        second["variables"] = ["SECOND"]
        catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [first, second], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        result = catalog.compose({"usage": "permit"},
                                 variables={"FIRST": "one", "SECOND": "two"},
                                 required_variables={"FIRST", "SECOND"})
        self.assertEqual(result["text"], "First one.\n\nSecond two.\n")
        self.assertEqual([row["id"] for row in result["clauses"]],
                         ["first-detail", "second-detail"])

    def test_search_prefers_clause_that_uses_stated_parameter(self):
        plain = clause("plain-law", "A governing law applies.",
                       [("governing_law", "require")], order=1)
        specific = clause("named-law", "The governing law is {{GOVERNING_LAW_JURISDICTION}}.",
                          [("governing_law", "require")], order=2)
        specific["variables"] = ["GOVERNING_LAW_JURISDICTION"]
        definition = AttributeDefinition(
            id="governing_law", category="legal", complexity=1,
            question="Choose a governing law?", options=("require", "no_preference"),
            parameters={"jurisdiction": {"type": "string", "prompt": "Which jurisdiction?",
                                         "required_when": ["require"]}})
        catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [plain, specific], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        current = GenerationSession((definition,), catalog,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:legal", "specify")
        current.answer("governing_law", "require",
                       parameters={"jurisdiction": "Wisconsin"})
        package = current.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual(package["LICENSE"], "The governing law is Wisconsin.\n")

    def test_inactive_parameter_clause_cannot_hide_answerable_alternative(self):
        usage = AttributeDefinition(
            id="usage", category="usage", complexity=1, question="Allow use?",
            options=("permit", "no_preference"))
        law = AttributeDefinition(
            id="governing_law", category="legal", complexity=1,
            question="Set law?", options=("require", "no_preference"),
            parameters={"jurisdiction": {"type": "string", "prompt": "Which law?",
                                         "required_when": ["require"]}})
        inactive = clause("inactive-detail", "Use under {{GOVERNING_LAW_JURISDICTION}}.",
                          [("usage", "permit")], order=1)
        inactive["variables"] = ["GOVERNING_LAW_JURISDICTION"]
        answerable = clause("answerable-detail", "Use {{PROJECT_NAME}}.",
                            [("usage", "permit")], order=2)
        answerable["variables"] = ["PROJECT_NAME"]
        catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [inactive, answerable], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        current = GenerationSession((usage, law), catalog,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("category:legal", "no_preference")
        self.assertEqual(current.next_question()["id"], "variable:PROJECT_NAME")
        current.answer("variable:PROJECT_NAME", "Example")
        self.assertEqual(current.package()["LICENSE"], "Use Example.\n")

    def test_equivalence_preserves_selected_scope(self):
        entity_id = "123456789abc4def8abc123456789abc"
        spec_sha256 = "a" * 64
        route = {"identifier": "Synthetic-1.0", "sha256": "b" * 64}
        ref = {"kind": "claim", "id": "synthetic-equivalence", "revision": 1}
        binding = {"schema": "software-commons/clause-qualification-v1",
                   "role": "equivalence", "target_kind": "license-equivalence",
                   "target_id": entity_id, "identifier": route["identifier"],
                   "spec_sha256": spec_sha256, "text_route": route}
        selected = {**ref, "predicate": "license-equivalence", "category": "derived",
                    "polarity": "affirmative", "modality": "descriptive",
                    "subject": f"e-{entity_id}",
                    "value": json.dumps(binding),
                    "scope": {"material": "software", "jurisdiction": "US",
                              "edition": "edition-a", "revision": "source-a"}}
        entry = {"spec_sha256": spec_sha256, "entity_id": entity_id,
                 "identifier": route["identifier"], "text_route": route,
                 "qualification": ref}
        def checked(row):
            return ClauseLibrary(
                {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                 "clauses": [], "rules": [], "equivalences": [row]},
                selected_claims=[selected],
                eligible_entities=[{"id": entity_id, "kind": "license", "state": "active",
                                    "identity_scope": {"edition": "edition-a",
                                                       "revision": "source-a"}}])
        catalog = checked(entry)
        equivalent = catalog.equivalences[0]
        self.assertEqual(equivalent["applicability"],
                         {"material": "software", "jurisdiction": "US"})
        self.assertFalse(catalog.equivalence_applies(equivalent, {"material": "software"}))
        self.assertFalse(catalog.equivalence_applies(equivalent,
                                                    {"material": "software", "jurisdiction": "CA"}))
        self.assertTrue(catalog.equivalence_applies(equivalent,
                                                   {"material": "software", "jurisdiction": "US"}))
        scoped_claim = {**selected, "scope": {**selected["scope"],
                                               "edition": "edition-a",
                                               "revision": "source-a"}}
        scoped_catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [], "rules": [], "equivalences": [entry]},
            selected_claims=[scoped_claim],
            eligible_entities=[{"id": entity_id, "kind": "license", "state": "active",
                                "identity_scope": {"edition": "edition-a",
                                                   "revision": "source-a"}}])
        scoped_equivalent = scoped_catalog.equivalences[0]
        stale_revision = {**selected, "scope": {**selected["scope"],
                                                "revision": "source-old"}}
        with self.assertRaisesRegex(ClauseError, "canonical edition or revision"):
            ClauseLibrary(
                {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                 "clauses": [], "rules": [], "equivalences": [entry]},
                selected_claims=[stale_revision],
                eligible_entities=[{"id": entity_id, "kind": "license",
                                    "state": "active", "identity_scope": {
                                        "edition": "edition-a", "revision": "source-a"}}])
        self.assertFalse(scoped_catalog.equivalence_applies(
            scoped_equivalent, {"material": "software", "jurisdiction": "US",
                                "edition": "edition-b"}))
        self.assertFalse(scoped_catalog.equivalence_applies(
            scoped_equivalent, {"material": "software", "jurisdiction": "US",
                                "revision": "source-b"}))
        self.assertTrue(scoped_catalog.equivalence_applies(
            scoped_equivalent, {"material": "software", "jurisdiction": "US",
                                "edition": "edition-a", "revision": "source-a"}))
        holder_claim = {**selected, "scope": {**selected["scope"],
                                                "rights-holder": "owner-a"}}
        holder_catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [], "rules": [], "equivalences": [entry]},
            selected_claims=[holder_claim],
            eligible_entities=[{"id": entity_id, "kind": "license", "state": "active",
                                "identity_scope": {"edition": "edition-a",
                                                   "revision": "source-a"}}])
        holder_equivalent = holder_catalog.equivalences[0]
        self.assertFalse(holder_catalog.equivalence_applies(
            holder_equivalent, {"material": "software", "jurisdiction": "US"}))
        self.assertFalse(holder_catalog.equivalence_applies(
            holder_equivalent, {"material": "software", "jurisdiction": "US",
                                "rights-holder": "owner-b"}))
        self.assertTrue(holder_catalog.equivalence_applies(
            holder_equivalent, {"material": "software", "jurisdiction": "US",
                                "rights-holder": "owner-a"}))
        duplicate = {**selected, "value": selected["value"].replace(
            '"role": "equivalence"', '"role": "equivalence", "role": "equivalence"')}
        with self.assertRaisesRegex(ClauseError, "machine-readable clause binding"):
            ClauseLibrary(
                {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                 "clauses": [], "rules": [], "equivalences": [entry]},
                selected_claims=[duplicate],
                eligible_entities=[{"id": entity_id, "kind": "license", "state": "active"}])
        prohibited = {**selected, "category": "normative", "modality": "prohibited"}
        with self.assertRaisesRegex(ClauseError, "positive equivalence"):
            ClauseLibrary(
                {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                 "clauses": [], "rules": [], "equivalences": [entry]},
                selected_claims=[prohibited],
                eligible_entities=[{"id": entity_id, "kind": "license", "state": "active"}])
        for extra in ({"approval": "OSI-approved"},
                      {"applicability": {"material": "documentation"}}):
            with self.subTest(extra=extra), self.assertRaisesRegex(
                    ClauseError, "invalid exact existing-license equivalence"):
                checked({**entry, **extra})
        with self.assertRaisesRegex(ClauseError, "exact authoritative text route"):
            checked({**entry, "text_route": {**route, "approval": "OSI-approved"}})

    def test_rendered_unit_digest_covers_only_emitted_segment(self):
        original = "Synthetic clause. \t\n"
        record = clause("trailing-unit", original, [("usage", "permit")])
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": [], "equivalences": []}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        rendered = checked.compose({"usage": "permit"})
        self.assertEqual(rendered["text"], "Synthetic clause.\n")
        unit = rendered["clauses"][0]
        self.assertEqual(unit["text_sha256"], sha256(original.encode()).hexdigest())
        self.assertEqual(unit["text"], "Synthetic clause.")
        self.assertEqual(unit["rendered_sha256"],
                         sha256(unit["text"].encode()).hexdigest())
        self.assertEqual("\n\n".join(row["text"] for row in rendered["clauses"]) + "\n",
                         rendered["text"])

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
        record["applicability"] = {"material": "software", "activity": "use"}
        entity = {"id": entity_id, "kind": "clause", "state": "active",
                  "clause_key": record["id"],
                  "identity_claim": {"kind": "claim", "id": "test-clause-identity", "revision": 1}}
        identity = {**entity["identity_claim"], "subject": f"e-{entity_id}",
                    "predicate": "clause-identity", "polarity": "affirmative"}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        empty_expression = {key: value for key, value in record.items()
                            if key != "synthetic_entity"}
        empty_expression["expresses"] = []
        with self.assertRaisesRegex(ClauseError, "operative clause must express"):
            ClauseLibrary({**data, "clauses": [empty_expression]},
                          selected_claims=[identity], eligible_entities=[entity])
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
                    "polarity": "affirmative", "modality": "permitted",
                    "value": json.dumps(binding),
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
            production = {**data, "clauses": [{key: value for key, value in record.items()
                                                if key != "synthetic_entity"}]}
            return ClauseLibrary(production, selected_claims=rows, eligible_entities=entities)
        self.assertIn("test-clause", checked().clauses)
        scope = {"clause-id": record["id"], "clause-version": record["version"]}
        self.assertIn("test-clause", checked([{**identity, "scope": scope}, *selected[1:]],
                                             [{**entity, "identity_scope": scope}]).clauses)
        for invalid in ({"clause-id": "another-key"}, {"clause-version": "9.9.9"}, None):
            with self.subTest(scope=invalid):
                with self.assertRaisesRegex(ClauseError, "identity scope"):
                    checked([{**identity, "scope": invalid}, *selected[1:]])
                with self.assertRaisesRegex(ClauseError, "identity scope"):
                    checked(entities=[{**entity, "identity_scope": invalid}])
        public = checked().compose(
            {"usage": "permit"}, context={"material": "software", "activity": "use"})
        self.assertIsNone(public["text"])
        self.assertIn("validated knowledge snapshot", public["unsupported"][0]["reason"])
        production = checked()
        with self.assertRaisesRegex(AttributeError, "synthetic is read-only"):
            production.synthetic = True
        with self.assertRaisesRegex(AttributeError, "_sealed is read-only"):
            production._sealed = False
        self.assertFalse(production.synthetic)
        self.assertIsNone(production.compose(
            {"usage": "permit"}, context={"material": "software",
                                          "activity": "use"})["text"])
        archived = KnowledgeSnapshot(REVISION, definitions(), (),
                                     "archive-observation", "a" * 40)
        archived_session = GenerationSession(
            archived, production, context={"material": "software", "activity": "use"})
        for category in archived_session.categories:
            archived_session.answer(f"category:{category}",
                                    "specify" if category == "usage" else "no_preference")
        archived_session.answer("usage", "permit")
        self.assertEqual(archived_session.package()["status"], "unsupported")
        self.assertIsNone(archived_session.package()["LICENSE"])
        self.assertIsNone(checked()._compose_unchecked({"usage": "permit"})["text"])
        self.assertIsNone(checked()._compose_unchecked(
            {"usage": "permit"}, context={"material": "software",
                                           "activity": "distribute"})["text"])
        self.assertIsNone(checked()._compose_unchecked(
            {"usage": "permit"}, context={"material": "documentation",
                                           "activity": "use"})["text"])
        self.assertEqual(checked()._compose_unchecked(
            {"usage": "permit"}, context={"material": "software",
                                           "activity": "use"})["text"],
            "Synthetic text.\n")
        scoped = checked([identity, {**meaning,
                                     "scope": {**meaning["scope"],
                                               "representation": "source-form"}},
                          reuse, composition])
        self.assertIsNone(scoped._compose_unchecked(
            {"usage": "permit"}, context={"material": "software",
                                          "activity": "use"})["text"])
        self.assertIsNone(scoped._compose_unchecked(
            {"usage": "permit"}, context={"material": "software",
                                          "activity": "use",
                                          "representation": "binary-form"})["text"])
        matched = scoped._compose_unchecked(
            {"usage": "permit"}, context={"material": "software",
                                          "activity": "use",
                                          "representation": "source-form"})
        self.assertEqual(matched["text"], "Synthetic text.\n")
        self.assertEqual(matched["clauses"][0]["selected_scope"]["representation"],
                         "source-form")
        for role, row in (("meaning", meaning), ("composition", composition)):
            with self.subTest(reuse_action_role=role):
                scoped_row = {**row, "scope": {**row["scope"],
                                                  "reuse-action": "quote"}}
                rows = [identity, scoped_row if role == "meaning" else meaning,
                        reuse, scoped_row if role == "composition" else composition]
                with self.assertRaisesRegex(ClauseError, "reuse-action"):
                    checked(rows)
        for field in ("revision", "provenance"):
            with self.subTest(scope_field=field):
                scoped_reuse = checked([identity, meaning,
                                       {**reuse, "scope": {**reuse["scope"],
                                                           field: "source-a"}},
                                       composition])
                self.assertIsNone(scoped_reuse._compose_unchecked(
                    {"usage": "permit"}, context={"material": "software",
                                                  "activity": "use",
                                                  field: "source-b"})["text"])
                self.assertEqual(scoped_reuse._compose_unchecked(
                    {"usage": "permit"}, context={"material": "software",
                                                  "activity": "use",
                                                  field: "source-a"})["text"],
                    "Synthetic text.\n")
        record["applicability"] = {"material": "software"}
        with self.assertRaisesRegex(ClauseError, "selected meaning scope"):
            checked([identity,
                     selected_row(MEANING, "meaning", "clause-meaning"),
                     selected_row(REUSE, "reuse", "clause-reuse"),
                     selected_row(COMPOSITION, "composition", "clause-composition")])
        record["applicability"] = {"material": "software", "activity": "use"}
        with self.assertRaisesRegex(ClauseError, "omits selected meaning scope"):
            checked([identity, {**meaning,
                                "scope": {**meaning["scope"], "territory": "zone-a"}},
                     reuse, composition])
        with self.assertRaisesRegex(ClauseError, "omits selected composition scope"):
            checked([identity, meaning, reuse,
                     {**composition, "scope": {**composition["scope"],
                                                "jurisdiction": "zone-a"}}])
        holder_meaning = {**meaning, "scope": {**meaning["scope"],
                                                "rights-holder": "owner-a"}}
        with self.assertRaisesRegex(ClauseError, "scope conflicts across claims"):
            checked([identity, holder_meaning, reuse, composition])
        record["applicability"] = {**record["applicability"],
                                   "rights-holder": "owner-a"}
        holder_meaning = selected_row(MEANING, "meaning", "clause-meaning")
        holder_meaning["scope"]["rights-holder"] = "owner-a"
        holder_reuse = selected_row(REUSE, "reuse", "clause-reuse")
        holder_composition = selected_row(COMPOSITION, "composition", "clause-composition")
        with self.assertRaisesRegex(ClauseError, "scope conflicts across claims"):
            checked([identity, holder_meaning, holder_reuse, holder_composition])
        holder_reuse = {**holder_reuse, "scope": {**holder_reuse["scope"],
                                                  "rights-holder": "owner-a"}}
        holder_catalog = checked([identity, holder_meaning,
                                  holder_reuse, holder_composition])
        self.assertIsNone(holder_catalog._compose_unchecked(
            {"usage": "permit"}, context={"material": "software", "activity": "use",
                                          "rights-holder": "owner-b"})["text"])
        self.assertIsNotNone(holder_catalog._compose_unchecked(
            {"usage": "permit"}, context={"material": "software", "activity": "use",
                                          "rights-holder": "owner-a"})["text"])
        record["applicability"].pop("rights-holder")
        for role, selected_claim, predicate in (
                ("meaning", meaning, "clause-meaning"),
                ("reuse", reuse, "clause-reuse")):
            with self.subTest(role=role), self.assertRaisesRegex(
                    ClauseError, f"selected {role} spec revision"):
                invalid = {**selected_claim,
                           "scope": {**selected_claim["scope"],
                                     "spec-revision": "0" * 64}}
                checked([identity,
                         invalid if role == "meaning" else meaning,
                         invalid if role == "reuse" else reuse,
                         composition])
        with self.assertRaisesRegex(ClauseError, "selected composition text revision"):
            checked([identity, meaning, reuse,
                     {**composition, "scope": {**composition["scope"],
                                                "text-revision": "0" * 64}}])
        with self.assertRaisesRegex(ClauseError, "expressed decision direction"):
            checked([identity, {**meaning, "modality": "prohibited"},
                     reuse, composition])
        conflicting_ref = {"kind": "claim", "id": "conflicting-meaning", "revision": 1}
        conflicting = selected_row(conflicting_ref, "meaning", "clause-meaning")
        conflicting["modality"] = "prohibited"
        bound_meaning = {**meaning, "value": json.dumps({
            **json.loads(meaning["value"]), "expression": record["expresses"][0]})}
        conflicting["value"] = json.dumps({
            **json.loads(conflicting["value"]), "expression": record["expresses"][0]})
        record["qualifications"]["meaning"] = [MEANING, conflicting_ref]
        with self.assertRaisesRegex(ClauseError, "bound decision direction"):
            checked([identity, bound_meaning, conflicting, reuse, composition])
        record["qualifications"]["meaning"] = MEANING
        record["expresses"] = [{"attribute": "usage", "decision": "conditional"}]
        with self.assertRaisesRegex(ClauseError, "conditional decision needs"):
            checked([identity, meaning, reuse, composition])
        record["expresses"] = [{"attribute": "usage", "decision": "conditional",
                                "direction": "grant"}]
        conditional_meaning = selected_row(MEANING, "meaning", "clause-meaning")
        conditional_reuse = selected_row(REUSE, "reuse", "clause-reuse")
        conditional_composition = selected_row(COMPOSITION, "composition",
                                               "clause-composition")
        conditional_rows = [identity, conditional_meaning, conditional_reuse,
                            conditional_composition]
        conditional_library = checked(conditional_rows)
        conditional_library.validate_rule_references((AttributeDefinition(
            id="usage", category="usage", question="Conditional use?", complexity=1,
            options=("permit", "conditional", "no_preference"), direction="grant"),))
        with self.assertRaisesRegex(ClauseError, "conditional direction differs"):
            conditional_library.validate_rule_references((AttributeDefinition(
                id="usage", category="usage", question="Conditional duty?", complexity=1,
                options=("require", "conditional", "no_preference"), direction="duty"),))
        self.assertEqual(conditional_library._compose_unchecked(
            {"usage": "conditional"},
            context={"material": "software", "activity": "use"})["text"],
            "Synthetic text.\n")
        with self.assertRaisesRegex(ClauseError, "expressed decision direction"):
            checked([identity, {**conditional_meaning, "modality": "prohibited"},
                     conditional_reuse, conditional_composition])
        record["expresses"] = [{"attribute": "usage", "decision": "permit"},
                               {"attribute": "notice", "decision": "require"}]
        duty_ref = {"kind": "claim", "id": "test-clause-duty-meaning", "revision": 1}
        mixed_grant = selected_row(MEANING, "meaning", "clause-meaning")
        mixed_reuse = selected_row(REUSE, "reuse", "clause-reuse")
        mixed_composition = selected_row(COMPOSITION, "composition", "clause-composition")
        with self.assertRaisesRegex(ClauseError, "expressed decision direction"):
            checked([identity, mixed_grant, mixed_reuse, mixed_composition])
        mixed_duty = {**selected_row(duty_ref, "meaning", "clause-meaning"),
                      "modality": "required"}
        mixed_grant["value"] = json.dumps({**json.loads(mixed_grant["value"]),
                                           "expression": record["expresses"][0]})
        mixed_duty["value"] = json.dumps({**json.loads(mixed_duty["value"]),
                                          "expression": record["expresses"][1]})
        record["qualifications"]["meaning"] = [MEANING, duty_ref]
        reversed_grant = {**mixed_grant, "value": json.dumps({
            **json.loads(mixed_grant["value"]), "expression": record["expresses"][1]})}
        reversed_duty = {**mixed_duty, "value": json.dumps({
            **json.loads(mixed_duty["value"]), "expression": record["expresses"][0]})}
        with self.assertRaisesRegex(ClauseError, "bound decision direction"):
            checked([identity, reversed_grant, reversed_duty,
                     mixed_reuse, mixed_composition])
        derived_duty = {**mixed_duty, "category": "derived",
                        "modality": "descriptive"}
        with self.assertRaisesRegex(ClauseError, "selected meaning does not support"):
            checked([identity, mixed_grant, derived_duty,
                     mixed_reuse, mixed_composition])
        mixed_library = checked([identity, mixed_grant, mixed_duty,
                                 mixed_reuse, mixed_composition])
        self.assertEqual(mixed_library._compose_unchecked(
            {"usage": "permit", "notice": "require"},
            context={"material": "software", "activity": "use"})["text"],
            "Synthetic text.\n")
        with self.assertRaisesRegex(ClauseError, "expressed decision is absent"):
            mixed_library.validate_rule_references((AttributeDefinition(
                id="usage", category="usage", question="Use?", complexity=1,
                options=("permit", "no_preference")),))
        record["expresses"][1]["decision"] = "permit"
        record["qualifications"]["meaning"] = MEANING
        two_grants = selected_row(MEANING, "meaning", "clause-meaning")
        two_grants["value"] = json.dumps({
            **json.loads(two_grants["value"]), "expression": record["expresses"][0]})
        descriptive_second = selected_row(duty_ref, "meaning", "clause-meaning")
        descriptive_second["category"] = "derived"
        descriptive_second["modality"] = "descriptive"
        descriptive_second["value"] = json.dumps({
            **json.loads(descriptive_second["value"]),
            "expression": record["expresses"][1]})
        two_reuse = selected_row(REUSE, "reuse", "clause-reuse")
        two_composition = selected_row(COMPOSITION, "composition", "clause-composition")
        record["qualifications"]["meaning"] = [MEANING, duty_ref]
        with self.assertRaisesRegex(ClauseError, "operative expression needs normative"):
            checked([identity, two_grants, descriptive_second,
                     two_reuse, two_composition])
        record["qualifications"]["meaning"] = MEANING
        record["expresses"] = [{"attribute": "usage", "decision": "permit"}]
        with self.assertRaisesRegex(ClauseError, "affirmative"):
            checked([identity, {**meaning, "polarity": "negative"}, reuse, composition])
        with self.assertRaisesRegex(ClauseError, "affirmative"):
            checked([identity, meaning, {**reuse, "category": "descriptive"}, composition])
        for modality in ("prohibited", "obligatory", "descriptive"):
            with self.subTest(composition_modality=modality), self.assertRaisesRegex(
                    ClauseError, "composition finding does not permit"):
                checked([identity, meaning, reuse,
                         {**composition, "modality": modality}])
        self.assertIn("test-clause", checked(
            [identity, meaning, reuse,
             {**composition, "category": "derived", "modality": "descriptive"}]).clauses)
        for modality in ("prohibited", "obligatory", "descriptive"):
            with self.subTest(modality=modality), self.assertRaisesRegex(
                    ClauseError, "reuse finding does not permit composition"):
                checked([identity, meaning, {**reuse, "modality": modality}, composition])
        self.assertIn("test-clause", checked(
            [identity, meaning, {**reuse, "category": "derived", "modality": "descriptive"},
             composition]).clauses)
        with self.assertRaisesRegex(ClauseError, "selected bounded-risk prerequisite"):
            checked([identity, meaning,
                     {**reuse, "modality": "conditional",
                      "conditions": ["Only after third-party rights are cleared."]},
                     composition])
        risk_ref = {"kind": "claim", "id": "test-bounded-risk", "revision": 1}
        risk_value = {
            "schema": "software-commons/bounded-wording-risk-v1",
            "decision": "accept-bounded-risk", "decision_sha256": "a" * 64,
            "target_id": record["id"], "target_version": record["version"],
            "text_sha256": record["text_sha256"],
            "uses": ["compose", "commercial-redistribute"],
            "owner_rights": "rights-held-only", "external_rights": "uncertain",
            "adverse_claims": [],
        }
        risk = {**risk_ref, "subject": reuse["subject"],
                "predicate": "project-risk-acceptance", "category": "documented",
                "modality": "descriptive", "polarity": "affirmative",
                "scope": {"clause-id": record["id"],
                          "clause-version": record["version"],
                          "text-revision": record["text_sha256"],
                          "rights-holder": "synthetic-owner",
                          "reuse-action": "compose", "decision-revision": "a" * 64},
                "revalidation": {"due": "2099-01-01T00:00:00Z"},
                "value": json.dumps(risk_value)}
        bounded_reuse = {**reuse, "modality": "conditional",
                         "conditions": [
                             "Selected bounded project risk acceptance test-bounded-risk "
                             "revision 1 applies to this exact wording and commercial composition."],
                         "value": json.dumps({**json.loads(reuse["value"]),
                                              "reuse_prerequisites": [
                                                  {"kind": "selected-bounded-risk",
                                                   "claim": risk_ref}]})}
        bounded_library = checked([identity, meaning, bounded_reuse, composition, risk])
        self.assertIn("test-clause", bounded_library.clauses)
        disclosure = bounded_library.wording_risk_disclosures(["test-clause"])
        self.assertEqual(len(disclosure), 1)
        self.assertEqual(disclosure[0]["claim"], risk_ref)
        self.assertIn("Third-party wording rights remain uncertain",
                      disclosure[0]["message"])
        synthetic_record = {**record, "synthetic_entity": {
            **record["synthetic_entity"], "id": entity_id}}
        synthetic_library = ClauseLibrary(
            {**data, "clauses": [synthetic_record]},
            selected_claims=[meaning, bounded_reuse, composition, risk], synthetic=True)
        snapshot = KnowledgeSnapshot.from_fixture((definitions()[0],), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}}], revision=REVISION)
        live = GenerationSession(
            snapshot, synthetic_library,
            allow_synthetic=True,
            context={"material": "software", "activity": "use"})
        live.answer("category:usage", "specify")
        live.answer("usage", "permit")
        preview = live.package()
        self.assertEqual(preview["status"], "synthetic-test-only")
        self.assertIsNotNone(preview["LICENSE"])
        self.assertEqual(preview["review.json"]["risks"][0]["claim"], risk_ref)
        from tools.selection_engine import SelectionSession
        chooser = SelectionSession(snapshot)
        chooser.answer("usage", "permit", strength="mandatory")
        original = live._draft_evidence

        def withdraw_after_render(package):
            result = original(package)
            synthetic_library.withdraw_bounded_risk(risk_ref)
            return result

        with patch.object(live, "_draft_evidence", side_effect=withdraw_after_render):
            with self.assertRaisesRegex(GenerationError, "wording-risk"):
                live.compare_profile("one")
        for operation in (lambda: live._review_selection(chooser, preview),
                          lambda: live._comparison_candidates(preview),
                          lambda: live._comparison_gaps(preview),
                          lambda: live._find_terms(["usage"], preview)):
            with self.assertRaisesRegex(GenerationError, "wording-risk"):
                operation()
        after_withdrawal = live.package()
        self.assertEqual(after_withdrawal["status"], "unsupported")
        self.assertIsNone(after_withdrawal["LICENSE"])
        self.assertIn("Reuse authorization", live.next_question()["text"])
        self.assertNotIn("inactive licensing choice",
                         after_withdrawal["review.json"]["unsupported_provisions"][0]["reason"])
        with self.assertRaisesRegex(ClauseError, "bounded-risk decision is not selected"):
            checked([identity, meaning, bounded_reuse, composition])
        with self.assertRaisesRegex(ClauseError, "reuse conditions differ"):
            checked([identity, meaning, {**bounded_reuse,
                    "conditions": ["Only after third-party rights are cleared."]},
                    composition, risk])
        with self.assertRaisesRegex(ClauseError, "decision scope differs"):
            checked([identity, meaning, bounded_reuse, composition,
                     {**risk, "scope": {**risk["scope"],
                                        "rights-holder": "another-owner"}}])
        for change, message in (
            ({"text_sha256": "b" * 64}, "does not cover exact text"),
            ({"uses": ["compose"]}, "does not cover exact text"),
            ({"adverse_claims": ["competing claim"]}, "does not cover exact text"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ClauseError, message):
                checked([identity, meaning, bounded_reuse, composition,
                         {**risk, "value": json.dumps({**risk_value, **change})}])
        with self.assertRaisesRegex(ClauseError, "review has expired"):
            checked([identity, meaning, bounded_reuse, composition,
                     {**risk, "revalidation": {"due": "2000-01-01T00:00:00Z"}}])
        entered, release, withdrawn = Event(), Event(), Event()
        rendered = {}
        original_compose = bounded_library._compose_locked
        def slow_compose(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(2))
            return original_compose(*args, **kwargs)
        with patch.object(bounded_library, "_compose_locked", side_effect=slow_compose):
            composing = Thread(target=lambda: rendered.update(
                bounded_library._compose_unchecked(
                    {"usage": "permit"},
                    context={"material": "software", "activity": "use"})), daemon=True)
            withdrawing = Thread(target=lambda: (
                bounded_library.withdraw_bounded_risk(risk_ref), withdrawn.set()), daemon=True)
            composing.start()
            self.assertTrue(entered.wait(2))
            withdrawing.start()
            try:
                self.assertFalse(withdrawn.wait(0.02))
            finally:
                release.set()
            composing.join(2)
            withdrawing.join(2)
        self.assertTrue(withdrawn.is_set())
        self.assertIsNotNone(rendered.get("text"))
        self.assertIsNone(bounded_library._compose_unchecked(
            {"usage": "permit"}, context={"material": "software", "activity": "use"})["text"])
        for role, rows in (
            ("meaning", [identity, {**meaning, "modality": "conditional",
                                   "conditions": ["Only for the exact catalog scope."]},
                         reuse, composition]),
            ("composition", [identity, meaning, reuse,
                             {**composition, "modality": "conditional",
                              "conditions": ["Only if every unit is present."]}]),
        ):
            with self.subTest(role=role), self.assertRaisesRegex(
                    ClauseError, f"conditional {role} finding"):
                checked(rows)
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
        snapshot = KnowledgeSnapshot._from_pinned_export(
            {"release": {"repository": "software-commons/license-index",
                         "synthetic": False, "outcome": "structure-and-recorded-review-qualified",
                         "release": REVISION, "source_commit": "a" * 40},
             "entities": rows, "claims": []},
            definitions())
        self.assertEqual([row.id for row in snapshot.candidates], [license_entity["id"]])

    def test_live_consumers_expire_together_at_earliest_selected_deadline(self):
        from datetime import datetime, timedelta, timezone
        from tools.selection_engine import SelectionSession

        dates = ["2099-04-01T00:00:00Z", "2099-01-01T00:00:00Z"]
        claims = [{"claim": dict(ref, revalidation={"due": due}), "dependencies": []}
                  for ref, due in zip((MEANING, REUSE), dates)]
        entities = [dict(id=letter * 12 + "4" + letter * 19, name=letter, kind="license", state="active",
                         identity_scope={}, crosswalks=[]) for letter in "ab"]
        export = dict(release=dict(repository="software-commons/license-index", synthetic=False,
                                   outcome="structure-and-recorded-review-qualified",
                                   release=REVISION, source_commit="a" * 40),
                      entities=entities, claims=claims)
        snapshot = KnowledgeSnapshot._from_pinned_export(export, definitions())
        library = ClauseLibrary(dict(schema_version="1.0.0", knowledge_revision=REVISION,
                                     clauses=[], rules=[]), selected_claims=claims, eligible_entities=entities)
        choose = SelectionSession(snapshot)
        draft = GenerationSession(snapshot, library)
        left, right = (item["id"] for item in entities)
        deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)
        with patch("tools.licensing_framework.datetime", wraps=datetime) as clock:
            clock.now.return_value = deadline
            self.assertEqual(choose.result()["candidate_count"], 2)
            choose.compare_profiles(left, right)
            draft.package()
            expired = deadline + timedelta(microseconds=1)

            def expire(*args, **kwargs):
                clock.now.return_value = expired

            from types import SimpleNamespace
            from tools.index import parser
            from tools import licensing_cli as cli

            catalog = SimpleNamespace(root=Path("."), packaged={}, text=None)
            for extra in ([], ["--also", right, left]):
                clock.now.return_value = deadline
                args = parser().parse_args(["compare", left, right, "--policy", "fixture", "--json",
                                            "--legal", *extra])
                with (patch.object(cli, "load_knowledge", return_value=(snapshot, {})) as load,
                      patch.object(cli, "_comparison_passages") as render):
                    def finish(*args):
                        if render.call_count == (2 if extra else 1):
                            expire()

                    render.side_effect = finish
                    with self.assertRaisesRegex(DataError, "revalidation deadline"):
                        cli.compare_command(catalog, args)
                    self.assertEqual(render.call_count, 2 if extra else 1)
                    load.assert_called_once()
            clock.now.return_value = deadline
            with (patch.object(cli, "load_knowledge", return_value=(snapshot, {})) as load,
                  patch.object(cli, "_format_selection", side_effect=expire)):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    cli.choose_command(catalog, parser().parse_args(["choose", "--json"]))
                load.assert_called_once()
            clock.now.return_value = deadline
            with patch.object(draft, "_draft_evidence", side_effect=lambda package: expire() or []):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    draft.compare_profile(left)
            clock.now.return_value = deadline
            with patch("tools.generated_schema.validate_generated_package", side_effect=expire):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    draft.package()
            clock.now.return_value = deadline
            with (patch.object(draft, "_package_archive_locked", return_value=(b"fixture", [])),
                  patch("tools.distribution.validate_build_destination", side_effect=expire),
                  patch("tools.generation_engine.write_license") as write):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    draft.install_archive(Path("fixture.zip"))
                write.assert_not_called()
            for operation in (choose.result, lambda: choose.inspect_profile(left),
                              lambda: choose.compare_profiles(left, right), draft.package,
                              lambda: draft.compare_profile(left), lambda: SelectionSession(snapshot)):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    operation()
        self.assertNotIn("_selected_deadline", snapshot.to_dict())
        claims[0]["claim"]["revalidation"]["due"] = "2099-02-30T00:00:00Z"
        with self.assertRaisesRegex(DataError, "invalid selected evidence"):
            KnowledgeSnapshot._from_pinned_export(export, definitions())

    def test_clause_rejects_extra_unchecked_qualification_in_populated_catalog(self):
        record = clause("bounded-grant", "Recipients may run this synthetic work.",
                        [("usage", "permit")])
        record["qualifications"]["unchecked"] = {"kind": "claim",
                                                   "id": "unreviewed", "revision": 1}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        with self.assertRaisesRegex(ClauseError, "exactly meaning, reuse, and composition"):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

    def test_populated_clause_provenance_rejects_extra_reference_fields(self):
        record = clause("bounded-grant", "Recipients may run this synthetic work.",
                        [("usage", "permit")])
        record["qualifications"]["reuse"] = {**REUSE, "unchecked": "injected"}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        with self.assertRaisesRegex(ClauseError, "invalid exact claim reference"):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        record["qualifications"]["reuse"] = REUSE
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        definition = AttributeDefinition(id="usage", category="usage", question="Use?",
                                         complexity=1, options=("permit", "no_preference"))
        current = GenerationSession((definition,), checked, knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        package = current.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual(package["provenance.json"]["clauses"][0]["qualifications"]["reuse"],
                         REUSE)

    def test_direct_catalog_rejects_unenforced_clause_and_rule_fields(self):
        grant = {**clause("bounded", "Recipients may run this synthetic work.",
                           [("usage", "permit")]), "output_name": "LICENSE"}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [grant], "rules": []}
        with self.assertRaisesRegex(ClauseError, "unsupported clause fields"):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        rule = {"id": "extra-rule", "version": "1.0.0", "kind": "risk",
                "when": [{"attribute": "usage", "decision": "permit"}],
                "message": "Review use.", "question_ids": [],
                "qualification": INTERACTION, "clauses": ["bounded"]}
        data["clauses"] = []
        data["rules"] = [rule]
        with self.assertRaisesRegex(ClauseError, "unsupported composition rule fields"):
            ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)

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
                    "polarity": "affirmative", "modality": "permitted",
                    "value": json.dumps(binding),
                    "scope": {"profile-key": "basic-profile", "profile-version": "1.0.0",
                              "rule-id": "usage-rule", "rule-version": "1.0.0",
                              "spec-revision": digest}}
        def checked(claim=selected):
            return ClauseLibrary(data, selected_claims=[identity, claim],
                                 eligible_entities=[profile])
        self.assertEqual(checked().rules[0]["id"], "usage-rule")
        scope = {"profile-key": rule["profile_key"], "profile-version": rule["profile_version"]}
        for invalid in ({"profile-key": "different-profile"}, {"profile-version": "0.1.0"}, []):
            for source in ("registry", "claim"):
                with self.subTest(scope=invalid, source=source), self.assertRaisesRegex(ClauseError, "identity scope"):
                    ClauseLibrary(data, selected_claims=[{**identity, "scope": invalid if source == "claim" else scope},
                                                        selected],
                                  eligible_entities=[{**profile, "identity_scope": invalid if source == "registry" else scope}])
        with self.assertRaisesRegex(ClauseError, "activation direction is unsupported"):
            ClauseLibrary({**data, "rules": [{**rule, "when": [
                {"attribute": "usage", "decision": "permit", "direction": "duty"}]}]},
                selected_claims=[identity, selected], eligible_entities=[profile])
        with self.assertRaisesRegex(ClauseError, "omits or duplicates a selected composition rule"):
            ClauseLibrary({**data, "rules": []}, selected_claims=[identity, selected],
                          eligible_entities=[profile])
        self.assertEqual([item["id"] for item in checked().matching_rules(
            {"usage": "permit"}, context={"rule-id": "unrelated"})],
            ["usage-rule"])
        scoped_representation = checked({**selected, "scope": {**selected["scope"],
                                                                   "representation": "source-form"}})
        self.assertEqual(scoped_representation.matching_rules({"usage": "permit"}), [])
        self.assertEqual(scoped_representation.unresolved_rules(
            {"usage": "permit"})[0]["missing_context"], ["representation"])
        self.assertEqual([row["id"] for row in scoped_representation.matching_rules(
            {"usage": "permit"}, context={"representation": "source-form"})],
            ["usage-rule"])
        self.assertEqual(scoped_representation.matching_rules(
            {"usage": "permit"}, context={"representation": "binary-form"}), [])
        dual_rules = [{**rule, "id": "usage-source"}, {**rule, "id": "usage-binary"}]
        dual_data = {**data, "rules": dual_rules}
        provisional = ClauseLibrary(dual_data, selected_claims=[INTERACTION],
                                    synthetic=True)
        scoped_claims = []
        for member, representation in zip(provisional.rules,
                                          ("source-form", "binary-form")):
            scoped_binding = {**binding, "target_id": member["id"],
                              "rule_sha256": member["rule_sha256"]}
            scoped_claims.append({
                **selected, "id": "selected-" + member["id"],
                "value": json.dumps(scoped_binding),
                "scope": {**selected["scope"], "rule-id": member["id"],
                          "spec-revision": member["rule_sha256"],
                          "representation": representation},
            })
        dual_data["rules"] = [
            {**member, "qualification": {"kind": "claim",
                                         "id": "selected-" + member["id"],
                                         "revision": 1}}
            for member in dual_rules
        ]
        dual = ClauseLibrary(dual_data, selected_claims=[identity, *scoped_claims],
                             eligible_entities=[profile])
        self.assertEqual([item["id"] for item in dual.unresolved_rules(
            {"usage": "permit"})], ["usage-source", "usage-binary"])
        for representation, expected in (("source-form", "usage-source"),
                                         ("binary-form", "usage-binary")):
            with self.subTest(representation=representation):
                self.assertEqual([item["id"] for item in dual.matching_rules(
                    {"usage": "permit"}, context={"representation": representation})],
                    [expected])
                self.assertEqual(dual.unresolved_rules(
                    {"usage": "permit"}, context={"representation": representation}), [])
        scoped_documentary = checked({**selected, "scope": {**selected["scope"],
                                                              "edition": "edition-a",
                                                              "revision": "source-a"}})
        self.assertEqual([item["id"] for item in scoped_documentary.matching_rules(
            {"usage": "permit"})], ["usage-rule"])
        for context in ({"edition": "edition-b"}, {"revision": "source-b"}):
            with self.assertRaisesRegex(ClauseError, "selected rule scope conflicts"):
                scoped_documentary.matching_rules(
                    {"usage": "permit"}, context=context)
            with self.assertRaisesRegex(ClauseError, "selected rule scope conflicts"):
                scoped_documentary.unresolved_rules(
                    {"usage": "permit"}, context=context)
        scoped_source = checked({**selected, "scope": {**selected["scope"],
                                                      "source-commit": "source-a",
                                                      "source-artifact": "artifact-a"}})
        for context in ({"source-commit": "source-b"},
                        {"source-artifact": "artifact-b"}):
            with self.assertRaisesRegex(ClauseError, "selected rule scope conflicts"):
                scoped_source.matching_rules({"usage": "permit"}, context=context)
            current = GenerationSession((definitions()[0],), scoped_source,
                                        knowledge_revision=REVISION, context=context)
            current.answer("category:usage", "specify")
            before = current.state()
            with self.assertRaisesRegex(ClauseError, "selected rule scope conflicts"):
                current.answer("usage", "permit")
            self.assertEqual(current.state(), before)
            current.revise("category:usage", "no_preference")
        with self.assertRaisesRegex(ClauseError, "does not permit this clause assembly"):
            checked({**selected, "modality": "prohibited"})
        scoped = checked({**selected, "scope": {**selected["scope"],
                                                  "jurisdiction": "zone-a"}})
        self.assertEqual(scoped.matching_rules({"usage": "permit"}), [])
        self.assertEqual(scoped.unresolved_rules({"usage": "permit"})[0]["missing_context"],
                         ["jurisdiction"])
        self.assertEqual(scoped.matching_rules({"usage": "prohibit"}), [])
        self.assertEqual(scoped.unresolved_rules({"usage": "prohibit"}), [])
        self.assertEqual(scoped.matching_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-b"}), [])
        self.assertEqual(scoped.unresolved_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-b"}), [])
        self.assertEqual([row["id"] for row in scoped.matching_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-a"})],
            ["usage-rule"])
        scoped_both = checked({**selected, "scope": {**selected["scope"],
                                                     "jurisdiction": "zone-a",
                                                     "source-commit": "source-a"}})
        self.assertEqual(scoped_both.matching_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-b",
                                           "source-commit": "source-b"}), [])
        with self.assertRaisesRegex(ClauseError, "selected rule scope conflicts"):
            scoped_both.matching_rules({"usage": "permit"}, context={
                "jurisdiction": "zone-a", "source-commit": "source-b"})
        self.assertEqual(scoped.unresolved_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-a"}), [])
        holder = checked({**selected, "scope": {**selected["scope"],
                                               "rights-holder": "owner-a"}})
        self.assertEqual(holder.unresolved_rules(
            {"usage": "permit"})[0]["missing_context"], ["rights-holder"])
        self.assertEqual(holder.matching_rules(
            {"usage": "permit"}, context={"rights-holder": "owner-b"}), [])
        self.assertEqual([row["id"] for row in holder.matching_rules(
            {"usage": "permit"}, context={"rights-holder": "owner-a"})],
                         ["usage-rule"])
        current = GenerationSession((definitions()[0],), scoped,
                                    knowledge_revision=REVISION)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        self.assertEqual(current.analyze()["issues"][0]["missing_context"],
                         ["jurisdiction"])
        self.assertEqual(current.next_question()["kind"], "unsupported")
        self.assertIn("jurisdiction", current.next_question()["text"])
        preview = current.package()
        self.assertEqual(preview["status"], "unsupported")
        self.assertIsNone(preview["LICENSE"])
        self.assertEqual(preview["review.json"]["unsupported_provisions"][0]["missing_context"],
                         ["jurisdiction"])
        with self.assertRaisesRegex(ClauseError, "wrong predicate"):
            checked({**selected, "predicate": "clause-composition"})
        with self.assertRaisesRegex(ClauseError, "wrong subject"):
            checked({**selected, "subject": "e-00000000000040008000000000000000"})
        with self.assertRaisesRegex(ClauseError, "rule scope"):
            checked({**selected, "scope": {**selected["scope"],
                                           "profile-version": "2.0.0"}})
        rule["kind"] = "contradiction"
        contradiction_digest = ClauseLibrary(data, selected_claims=[INTERACTION],
                                             synthetic=True).rules[0]["rule_sha256"]
        contradiction = checked({**selected,
                                 "value": json.dumps({**binding,
                                                       "rule_sha256": contradiction_digest}),
                                 "scope": {**selected["scope"],
                                           "spec-revision": contradiction_digest,
                                           "jurisdiction": "zone-a"}})
        self.assertEqual(contradiction.matching_rules({"usage": "permit"}), [])
        self.assertEqual(contradiction.unresolved_rules(
            {"usage": "permit"})[0]["missing_context"], ["jurisdiction"])
        self.assertEqual(contradiction.matching_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-b"}), [])
        with self.assertRaisesRegex(AttributeError, "synthetic is read-only"):
            contradiction.synthetic = True
        with self.assertRaisesRegex(AttributeError, "_sealed is read-only"):
            contradiction._sealed = False
        self.assertEqual([row["id"] for row in contradiction.matching_rules(
            {"usage": "permit"}, context={"jurisdiction": "zone-a"})],
            ["usage-rule"])
        self.assertIsNone(contradiction.compose(
            {"usage": "permit"}, context={"jurisdiction": "zone-a"})["text"])

    def test_deep_clause_graph_and_large_search_return_structured_result(self):
        chain = [clause(f"deep-{index:04d}", f"Deep {index}.", [],
                        requires=[f"deep-{index + 1:04d}"] if index < 1099 else [])
                 for index in range(1100)]
        deep = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                              "clauses": chain, "rules": []},
                             selected_claims=SELECTED, synthetic=True)
        self.assertEqual(len(deep.clauses), 1100)
        many = [clause(f"choice-{index:04d}", f"Choice {index}.",
                       [(f"choice_{index:04d}", "permit")])
                for index in range(300)]
        wide = ClauseLibrary({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                              "clauses": many, "rules": []},
                             selected_claims=SELECTED, synthetic=True)
        result = wide.compose({f"choice_{index:04d}": "permit" for index in range(300)})
        self.assertIsNone(result["text"])
        self.assertIn("search depth limit", result["unsupported"][0]["reason"])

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

    def test_solver_tries_complete_alternative_after_dependency_needs_variable(self):
        preferred = clause("preferred", "Preferred use.", [("usage", "permit")],
                           requires=["required-detail"], order=1)
        alternative = clause("alternative", "Complete use.", [("usage", "permit")],
                             order=2)
        detail = clause("required-detail", "Detail {{DETAIL}}.",
                        [("usage", "permit")], order=100)
        detail["variables"] = ["DETAIL"]
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [preferred, alternative, detail], "rules": []}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        result = checked.compose({"usage": "permit"})
        self.assertEqual(result["text"], "Complete use.\n")
        self.assertFalse(result["unsupported"])
        only_preferred = ClauseLibrary({**data, "clauses": [preferred, detail]},
                                       selected_claims=SELECTED, synthetic=True)
        missing = only_preferred.compose({"usage": "permit"})
        self.assertIsNone(missing["text"])
        self.assertEqual(missing["unsupported"][0]["variables"], ["DETAIL"])


class PackageTests(unittest.TestCase):
    def test_domain_schema_rejects_external_reference_without_fetch(self):
        try:
            from tools.schema_check import _validate_local, validate_generated_package
        except ImportError:
            self.skipTest("jsonschema is only installed in the schema validation job")
        external = {"$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$ref": "https://example.invalid/forbidden-schema.json"}
        with patch("urllib.request.urlopen") as fetch:
            with self.assertRaisesRegex(Exception, "not in the local policy bundle"):
                _validate_local(external, {})
            with patch("tools.schema_check.read", return_value=external):
                with self.assertRaisesRegex(Exception, "not in the local policy bundle"):
                    validate_generated_package(self.ready().package(), Path.cwd())
            fetch.assert_not_called()

    def test_synthetic_risk_cannot_be_labeled_selected(self):
        risk = {"id": "usage-risk", "version": "1.0.0", "kind": "risk",
                "when": [{"attribute": "usage", "decision": "permit"}],
                "message": "Review the scope of use.", "question_ids": ["usage"],
                "qualification": INTERACTION}
        catalog = library(rules=[risk])
        with self.assertRaisesRegex(AttributeError, "synthetic is read-only"):
            catalog.synthetic = False
        current = GenerationSession(definitions(), catalog, knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        matched = next(row for row in current.package()["review.json"]["risks"]
                       if row["id"] == "usage-risk")
        self.assertEqual(matched["qualification"], "synthetic")

    def test_archive_install_rejects_canonical_input_directories(self):
        current = self.ready()
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            target = root / "licensing/clauses/records/draft.zip"
            target.parent.mkdir(parents=True)
            with patch("tools.generation_engine.write_license") as writer:
                with self.assertRaisesRegex(DataError,
                                            "outside the validated input directories"):
                    current.install_archive(target, allow_synthetic=True,
                                            source_root=root)
                writer.assert_not_called()
            self.assertFalse(target.exists())

    def test_directory_publication_is_refused(self):
        current = self.ready()
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "package"
            with self.assertRaisesRegex(GenerationError, "use install_archive"):
                current.install_package(output, allow_synthetic=True)
            self.assertFalse(output.exists())

    def test_exported_json_members_match_published_schemas(self):
        try:
            from jsonschema import ValidationError
            from tools.schema_check import validate_generated_package
        except ImportError:
            self.skipTest("jsonschema is only installed in the schema validation job")
        root = Path(__file__).resolve().parent.parent
        package = self.ready().package()
        self.assertIsNotNone(package["LICENSE"])
        self.assertTrue(package["provenance.json"]["clauses"])
        validate_generated_package(package, root)
        with self.assertRaisesRegex(DataError, "status"):
            validate_generated_package({**package, "status": "incomplete"}, root)
        altered = {**package, "provenance.json": {
            key: value for key, value in package["provenance.json"].items()
            if key != "qualification"}}
        with self.assertRaises(ValidationError):
            validate_generated_package(altered, root)

    def test_package_rejects_schema_valid_but_inconsistent_members(self):
        from copy import deepcopy
        from tools.generated_schema import validate_generated_package

        current = self.ready()
        original = current.package()
        root = Path(__file__).resolve().parents[1]
        for fault in ("reversed-grant", "extra-remedy", "wrong-parameter", "wrong-condition",
                      "duplicate-decision", "skipped-category", "answered-and-open",
                      "different-source", "wrong-status", "unanswered", "missing-text",
                      "promoted-synthetic", "invented-exception", "wrong-variable"):
            with self.subTest(fault=fault):
                package = deepcopy(original)
                spec, report = package["license.json"], package["review.json"]
                links = spec["relationships"]
                if fault == "wrong-variable":
                    package["provenance.json"]["applied_variables"]["COMMERCIAL_USE_THRESHOLD"] = "101"
                elif fault == "reversed-grant":
                    links["restrictions"].append(links["grants"].pop())
                elif fault == "extra-remedy":
                    links["remedies"].append("usage")
                elif fault == "wrong-parameter":
                    links["definitions"][0]["value"] = 101
                elif fault == "wrong-condition":
                    links["conditions"][0]["parameters"]["threshold"] = 101
                elif fault == "duplicate-decision":
                    spec["decisions"].append(deepcopy(spec["decisions"][0]))
                elif fault == "skipped-category":
                    next(r for r in spec["category_decisions"] if r["category"] == "usage")["decision"] = "no_preference"
                elif fault == "answered-and-open":
                    report["unanswered_categories"].append("usage")
                    spec["unanswered_categories"].append("usage")
                elif fault == "different-source":
                    spec["knowledge_revision"] = "other-revision"
                elif fault == "wrong-status":
                    report["status"] = "incomplete"
                elif fault == "unanswered":
                    report["unanswered_attributes"].append("remaining")
                elif fault == "missing-text":
                    package["LICENSE"] = None
                    package["provenance.json"]["license_sha256"] = None
                elif fault == "promoted-synthetic":
                    package["status"] = report["status"] = "ready"
                elif fault == "invented-exception":
                    links["exception_targets"] = {"special_exception": "usage"}
                with self.assertRaises(DataError):
                    validate_generated_package(package, root, library=current.library)

    def test_selected_wording_risk_disclosure_cannot_be_removed_from_package(self):
        from tools.generated_schema import validate_generated_package
        current = self.ready()
        package = current.package()
        trusted = current._compose(current._effective_decisions())
        notice = {"id": "wording-risk:usage-grant", "kind": "risk",
                  "message": "Bounded wording risk remains."}
        with patch.object(current.library, "wording_risk_disclosures",
                          return_value=[notice]):
            package["review.json"]["risks"].append(notice)
            validate_generated_package(package, Path.cwd(), library=current.library,
                                       expected_composition=trusted)
            package["review.json"]["risks"].remove(notice)
            with self.assertRaisesRegex(DataError, "wording-risk disclosures differ"):
                validate_generated_package(package, Path.cwd(), library=current.library,
                                           expected_composition=trusted)
            package["provenance.json"]["clauses"] = []
            with self.assertRaisesRegex(DataError, "differs from trusted composition"):
                validate_generated_package(package, Path.cwd(), library=current.library,
                                           expected_composition=trusted)

    def ready(self, *, equivalences=()):
        current = session(equivalences=equivalences)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category in {"usage", "commercial"} else "no_preference")
        current.answer("usage", "permit")
        current.answer("commercial_use", "conditional", parameters={"threshold": 100})
        current.answer("commercial_redistribution", "no_preference")
        return current

    def test_prompt_order_changes_interview_but_not_specification_or_archive(self):
        original = self.ready()
        prompts = {key: f"Choose {key}?" for key in reversed(original.categories)}
        options = dict(knowledge_revision=REVISION, allow_synthetic=True, category_prompts=prompts)
        fresh = GenerationSession(definitions(), original.library, **options)
        plain = session()
        self.assertNotEqual(fresh.next_question()["id"], plain.next_question()["id"])
        self.assertEqual(fresh.specification(), plain.specification())
        self.assertEqual(fresh.analyze(), plain.analyze())
        for key in ("warranty", "commercial"):
            fresh.answer("category:" + key, "explicit_absence")
            plain.answer("category:" + key, "explicit_absence")
        self.assertEqual(fresh.package()["summary.txt"], plain.package()["summary.txt"])
        restored = GenerationSession.from_checkpoint(
            definitions(), original.library, original.checkpoint(), **options)
        self.assertNotEqual(restored.categories, original.categories)
        self.assertEqual(restored.package(), original.package())
        self.assertEqual(restored.package_archive(allow_synthetic=True),
                         original.package_archive(allow_synthetic=True))

    def test_ready_package_independent_of_answer_insertion_order(self):
        patent = AttributeDefinition(
            id="patent_grant", category="patent", complexity=1,
            question="Grant patent rights?", options=("permit", "no_preference"))
        trademark = AttributeDefinition(
            id="trademark_use", category="trademark", complexity=1,
            question="Grant trademark rights?", options=("permit", "no_preference"))
        clauses = (
            clause("patent-grant", "Synthetic patent grant.",
                   [("patent_grant", "permit")], order=30),
            clause("trademark-grant", "Synthetic trademark grant.",
                   [("trademark_use", "permit")], order=40),
        )
        def build(order):
            current = GenerationSession(
                (*definitions(), patent, trademark),
                library(extra_clauses=clauses), knowledge_revision=REVISION,
                allow_synthetic=True)
            for category in current.categories:
                current.answer(f"category:{category}",
                               "specify" if category in {"usage", "patent", "trademark"}
                               else "no_preference")
            current.answer("usage", "permit")
            for identifier in order:
                current.answer(identifier, "permit")
            self.assertEqual(current.package()["status"], "synthetic-test-only")
            return current
        first = build(("patent_grant", "trademark_use"))
        second = build(("trademark_use", "patent_grant"))
        self.assertEqual(first.package(), second.package())
        self.assertEqual(first.package_archive(allow_synthetic=True),
                         second.package_archive(allow_synthetic=True))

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

    def test_ready_archive_validates_its_populated_members(self):
        current = self.ready()
        original = current.package()
        for member, change in (
                ("license.json", lambda row: row["decisions"][0].update(
                    decision="unsupported")),
                ("provenance.json", lambda row: row["clauses"][0].update(
                    rendered_sha256="bad")),
                ("review.json", lambda row: row["risks"].append(
                    {"kind": "risk"}))):
            with self.subTest(member=member):
                changed = json.loads(json.dumps(original))
                change(changed[member])
                with patch.object(current, "package", return_value=changed), \
                        self.assertRaises(DataError):
                    current.package_archive(allow_synthetic=True)

    def test_archive_expiry_during_staging_preserves_destination(self):
        from tools import li_install

        owner, method = ((li_install._WindowsInstall, "write") if li_install.os.name == "nt"
                         else (li_install, "_complete_file"))
        write = getattr(owner, method)
        for existing, expired in product((False, True), ("reuse", "selection")):
            with self.subTest(existing=existing, expired=expired), TemporaryDirectory() as temporary:
                current = self.ready()
                output = Path(temporary).resolve() / "package.zip"
                if existing:
                    output.write_bytes(b"previous")
                staged = Event()

                def finish(*args):
                    write(*args)
                    staged.set()

                original = current._require_selected_library

                def require_current():
                    original()
                    if staged.is_set() and expired == "selection":
                        raise DataError("selection expired during staging")

                with (patch.object(owner, method, finish),
                      patch.object(current, "_require_selected_library", side_effect=require_current),
                      patch.object(current.library, "_reuse_current",
                                   side_effect=lambda clause: not (staged.is_set() and expired == "reuse")),
                      self.assertRaisesRegex(DataError, "expired")):
                    current.install_archive(output, force=existing, allow_synthetic=True)
                self.assertTrue(staged.is_set())
                self.assertEqual(list(output.parent.iterdir()), [output] if existing else [])
                if existing:
                    self.assertEqual(output.read_bytes(), b"previous")

    def test_revision_during_archive_staging_preserves_destination(self):
        from tools import li_install

        owner, method = ((li_install._WindowsInstall, "write") if li_install.os.name == "nt"
                         else (li_install, "_complete_file"))
        write = getattr(owner, method)
        for existing in (False, True):
            with self.subTest(existing=existing), TemporaryDirectory() as temporary:
                current = self.ready()
                preview = current.package()
                output = Path(temporary).resolve() / "package.zip"
                if existing:
                    output.write_bytes(b"previous")

                def finish(*args):
                    write(*args)
                    current.revise("commercial_use", "conditional", parameters={"threshold": 101})

                with (patch.object(owner, method, finish),
                      self.assertRaisesRegex(GenerationError, "draft changed during installation")):
                    current.install_archive(output, force=existing, allow_synthetic=True,
                                            expected_package=preview if existing else None)
                self.assertNotEqual(current.package()["LICENSE"], preview["LICENSE"])
                self.assertEqual(list(output.parent.iterdir()), [output] if existing else [])
                if existing:
                    self.assertEqual(output.read_bytes(), b"previous")

    def test_install_binds_report_even_without_an_explicit_digest(self):
        current = self.ready()
        preview = current.package()
        with TemporaryDirectory() as temporary:
            output = Path(temporary).resolve() / "draft.zip"
            current.install_archive(output, allow_synthetic=True, expected_package=preview)
            original = output.read_bytes()
            current.revise("commercial_use", "conditional", parameters={"threshold": 101})
            self.assertNotEqual(preview["LICENSE"], current.package()["LICENSE"])
            with self.assertRaisesRegex(GenerationError, "package differs"):
                current.install_archive(output, force=True, allow_synthetic=True, expected_package=preview)
            self.assertEqual(output.read_bytes(), original)
            changed = current.package()
            changed["summary.txt"] += " Stale summary."
            with self.assertRaisesRegex(GenerationError, "package differs"):
                current.install_archive(output, force=True, allow_synthetic=True, expected_package=changed)
            self.assertEqual(output.read_bytes(), original)

    def test_preview_sections_match_every_archive_member_byte_for_byte(self):
        from tools.licensing_cli import _generation_sections

        session = self.ready()
        package = session.package()
        sections = _generation_sections(package)
        with ZipFile(BytesIO(session.package_archive(allow_synthetic=True))) as archive:
            self.assertEqual(len(archive.namelist()), 5)
            for name in archive.namelist():
                with self.subTest(member=name):
                    header = f"--- {name} ---\n"
                    contents = [item.removeprefix(header).encode("utf-8")
                                for item in sections if item.startswith(header)]
                    self.assertEqual(contents, [archive.read(name)])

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
        with TemporaryDirectory() as temporary:
            output = Path(temporary).resolve() / "package.zip"
            preview = current.install_archive(output, dry_run=True, allow_synthetic=True)
            self.assertFalse(output.exists())
            self.assertEqual(preview["sha256"], sha256(archive).hexdigest())
            with self.assertRaisesRegex(GenerationError, "reviewed SHA-256"):
                current.install_archive(output, allow_synthetic=True, expected_sha256="0" * 64)
            self.assertFalse(output.exists())
            installed = current.install_archive(output, allow_synthetic=True,
                                                expected_sha256=preview["sha256"])
            with self.assertRaisesRegex(GenerationError, "reviewed SHA-256"):
                current.install_archive(output, force=True, allow_synthetic=True,
                                        expected_sha256="0" * 64)
            self.assertEqual(list(output.parent.iterdir()), [output])
            self.assertEqual(output.read_bytes(), archive)
            self.assertEqual(installed["output"], str(output))
            with ZipFile(output) as written:
                self.assertEqual(written.read("LICENSE"), first["LICENSE"].encode("utf-8"))
                self.assertEqual(set(written.namelist()), {"LICENSE", "license.json", "summary.txt",
                                                       "provenance.json", "review.json"})
            with self.assertRaises(InstallError):
                current.install_archive(output, allow_synthetic=True)
            replaced = current.install_archive(output, force=True, allow_synthetic=True)
            self.assertEqual(output.read_bytes(), archive)
            if replaced["preserved_output"] is not None:
                self.assertTrue(Path(replaced["preserved_output"]).is_file())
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
            current.install_archive(Path.cwd() / "unsupported-package.zip", allow_synthetic=True)

    def test_archive_observation_cannot_emit_production_text(self):
        snapshot = KnowledgeSnapshot(REVISION, definitions(), (),
                                     "archive-observation", "a" * 40)
        catalog = ClauseLibrary({"schema_version": "1.0.0",
                                 "knowledge_revision": REVISION,
                                 "clauses": [], "rules": []})
        current = GenerationSession(snapshot, catalog)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category in {"usage", "commercial"} else "no_preference")
        current.answer("usage", "permit")
        current.answer("commercial_use", "conditional", parameters={"threshold": 100})
        current.answer("commercial_redistribution", "no_preference")
        package = current.package()
        self.assertEqual(package["status"], "unsupported")
        self.assertIsNone(package["LICENSE"])
        self.assertEqual(package["provenance.json"]["qualification"],
                         "archive-observation")

    def test_bare_definitions_cannot_claim_selected_provenance(self):
        catalog = ClauseLibrary({"schema_version": "1.0.0",
                                 "knowledge_revision": REVISION,
                                 "clauses": [], "rules": []})
        current = GenerationSession(definitions(), catalog,
                                    knowledge_revision=REVISION)
        package = current.package()
        self.assertEqual(package["provenance.json"]["qualification"], "unverified")
        self.assertEqual(package["provenance.json"]["question_vocabulary_qualification"],
                         "unverified")
        self.assertEqual(GenerationSession(
            definitions(), catalog, knowledge_revision=REVISION,
            question_vocabulary_qualification="selected-sces").package()
            ["provenance.json"]["question_vocabulary_qualification"], "unverified")
        unchecked = KnowledgeSnapshot(REVISION, definitions(), (),
                                      "selected-sces", "a" * 40)
        unchecked_provenance = GenerationSession(unchecked, catalog).package()["provenance.json"]
        self.assertEqual(unchecked_provenance["qualification"], "unverified")
        self.assertEqual(unchecked_provenance["question_vocabulary_qualification"],
                         "unverified")
        with self.assertRaisesRegex(GenerationError, "question vocabulary qualification"):
            GenerationSession(unchecked, catalog,
                              question_vocabulary_qualification="selected-sces")

    def test_exact_qualified_existing_alternative_is_lost_after_material_change(self):
        current = self.ready()
        package = current.package()
        text_sha256 = sha256(package["LICENSE"].encode()).hexdigest()
        spec = current.specification()
        digest = sha256(encode({"decisions": spec["decisions"],
                                "category_decisions": spec["category_decisions"],
                                "context": spec["context"],
                                "applied_variables": package["provenance.json"]["applied_variables"]})).hexdigest()
        alternative = {
            "spec_sha256": digest, "entity_id": "synthetic-existing-instrument",
            "identifier": "Synthetic-1.0", "qualification": INTERACTION,
            "text_route": {"identifier": "Synthetic-1.0", "sha256": text_sha256},
        }
        current = self.ready(equivalences=[alternative])
        self.assertEqual(current.package()["existing_alternative"], alternative)
        reordered = GenerationSession.from_checkpoint(
            definitions(), current.library, current.checkpoint(),
            knowledge_revision=REVISION, allow_synthetic=True,
            category_prompts={key: f"Choose {key}?" for key in reversed(current.categories)})
        self.assertEqual(reordered.package()["existing_alternative"], alternative)
        from tools.licensing_cli import _preview_generation, _generation_sections
        package = current.package()
        with patch("tools.licensing_cli._print_line") as display:
            _preview_generation(package)
        preview = "\n".join(call.args[0] for call in display.call_args_list)
        for rendered in (preview, "\n".join(_generation_sections(package))):
            self.assertIn("Synthetic alternatives for testing only", rendered)
            self.assertIn("Synthetic-1.0 [synthetic-existing-instrument]", rendered)
            self.assertIn("synthetic-interaction@1", rendered)
            self.assertIn("LICENSE SHA-256: " + text_sha256, rendered)
            self.assertNotIn("Consider an existing license", rendered)
        with self.assertRaisesRegex(DataError, "displayed license text"):
            _generation_sections({**package, "LICENSE": package["LICENSE"] + " "})
        current.revise("commercial_use", "conditional", parameters={"threshold": 200})
        self.assertEqual(current.package()["existing_alternatives"], [])
        self.assertNotIn("Synthetic-1.0", "\n".join(_generation_sections(current.package())))

    def test_exact_existing_alternative_is_lost_after_variable_change(self):
        record = clause("named-use", "Recipients may run {{PROJECT_NAME}}.",
                        [("usage", "permit")])
        record["variables"] = ["PROJECT_NAME"]
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        current = GenerationSession(definitions(),
                                    ClauseLibrary(data, selected_claims=SELECTED, synthetic=True),
                                    knowledge_revision=REVISION, allow_synthetic=True)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category == "usage" else "no_preference")
        current.answer("usage", "permit")
        current.answer("variable:PROJECT_NAME", "First")
        initial = current.package()
        spec = current.specification()
        intent = {key: spec[key] for key in ("decisions", "category_decisions", "context")}
        unbound_digest = sha256(encode(intent)).hexdigest()
        digest = sha256(encode({**intent, "applied_variables": {"PROJECT_NAME": "First"}})).hexdigest()
        alternative = {"spec_sha256": digest,
                       "entity_id": "synthetic-existing-instrument",
                       "identifier": "Synthetic-1.0", "qualification": INTERACTION,
                       "text_route": {"identifier": "Synthetic-1.0",
                                      "sha256": sha256(initial["LICENSE"].encode()).hexdigest()}}
        data["equivalences"] = [alternative]
        from tools.licensing_cli import _format_generation_profile, _focus_generation_profile
        existing = alternative["entity_id"]
        snapshot = KnowledgeSnapshot.from_fixture(definitions(), [
            {"id": key, "name": key, "facts": {"usage": "permit"}} for key in (existing, "other")],
            revision=REVISION)
        current = GenerationSession(snapshot, ClauseLibrary(data, selected_claims=SELECTED, synthetic=True),
                                    allow_synthetic=True)
        self.assertEqual(current.compare_profile(existing)["existing_license_check"]["status"], "intent_only")
        self.assertNotIn("rendered_fields", current.compare_profile(existing))
        from tools.selection_engine import SelectionSession
        from tools.licensing_cli import _format_selection_review
        choose = SelectionSession(snapshot)
        choose.answer("usage", "permit", strength="mandatory")
        self.assertNotIn("rendered_fields", current.review_selection(choose))
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category == "usage" else "no_preference")
        current.answer("usage", "permit")
        current.answer("variable:PROJECT_NAME", "First")
        self.assertEqual(current.package()["existing_alternative"], alternative)
        report = current.compare_profile(existing)
        self.assertEqual(report["rendered_fields"], {"PROJECT_NAME": "First"})
        self.assertEqual(_focus_generation_profile(report, "usage")["rendered_fields"],
                         current.package()["license.json"]["rendered_fields"])
        self.assertIn("Project name: First", _format_generation_profile(report))
        review = current.review_selection(choose)
        self.assertEqual(review["rendered_fields"], report["rendered_fields"])
        self.assertIn("Project name: First", _format_selection_review(review, attribute="usage"))
        check = report["existing_license_check"]
        self.assertEqual(check["status"], "exact_match")
        self.assertTrue(check["synthetic"])
        self.assertEqual(check["checks"][0]["qualification"], INTERACTION)
        self.assertEqual(_focus_generation_profile(report, "usage")["existing_license_check"], check)
        text = _format_generation_profile(report)
        self.assertIn("Synthetic test only.", text)
        self.assertIn("Synthetic-1.0 [synthetic-interaction@1] Exact match", text)
        self.assertEqual(current.compare_profile("other")["existing_license_check"]["status"], "no_mapping")
        with patch.object(ClauseLibrary, "equivalence_applies", return_value=False):
            self.assertEqual(current.package()["existing_alternatives"], [])
            scope = current.compare_profile(existing)["existing_license_check"]
            self.assertEqual(scope["checks"][0]["differences"], ["scope"])
        data["equivalences"] = [dict(alternative, spec_sha256=unbound_digest)]
        other = GenerationSession.from_checkpoint(
            snapshot, ClauseLibrary(data, selected_claims=SELECTED, synthetic=True),
            current.checkpoint(), allow_synthetic=True)
        self.assertEqual(other.package()["LICENSE"], current.package()["LICENSE"])
        self.assertEqual(other.package()["existing_alternatives"], [])
        self.assertEqual(other.compare_profile(existing)["existing_license_check"]["checks"][0]["differences"],
                         ["specification"])
        current.revise("variable:PROJECT_NAME", "Second")
        self.assertEqual(current.specification(), spec)
        self.assertEqual(current.package()["existing_alternatives"], [])
        changed = current.compare_profile(existing)
        self.assertEqual(changed["rendered_fields"], {"PROJECT_NAME": "Second"})
        self.assertIn("Project name: Second", _format_generation_profile(changed))
        self.assertNotIn("Project name: First", _format_generation_profile(changed))
        refreshed = current.review_selection(choose)
        self.assertEqual(refreshed["rendered_fields"], changed["rendered_fields"])
        self.assertIn("Project name: Second", _format_selection_review(refreshed))
        self.assertEqual(review["rendered_fields"], {"PROJECT_NAME": "First"})
        self.assertEqual(changed["existing_license_check"]["status"], "no_exact_match")
        self.assertEqual(changed["existing_license_check"]["checks"][0]["differences"],
                         ["specification", "rendered_text"])
        self.assertIn("Unmatched checks — specification, rendered text", _format_generation_profile(changed))

    def test_variable_cannot_append_an_unqualified_operative_sentence(self):
        record = clause("named-use", "Recipients may run {{PROJECT_NAME}}.",
                        [("usage", "permit")])
        record["variables"] = ["PROJECT_NAME"]
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        library_under_test = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        current = GenerationSession(definitions(), library_under_test,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category == "usage" else "no_preference")
        current.answer("usage", "permit")
        with self.assertRaisesRegex(ClauseError, "single identifier token"):
            current.answer("variable:PROJECT_NAME",
                           "Project. Recipients must pay a royalty")
        self.assertNotIn("PROJECT_NAME", current.variables)
        current.answer("variable:PROJECT_NAME", "Project-One")
        self.assertEqual(current.package()["LICENSE"], "Recipients may run Project-One.\n")
        from hashlib import sha256
        for fault in ("missing-fields", "altered-fields", "changed-text", "changed-clause"):
            with self.subTest(fault=fault):
                package = current.package()
                spec = package["license.json"]
                provenance = package["provenance.json"]
                if fault == "missing-fields":
                    del spec["rendered_fields"]
                elif fault == "altered-fields":
                    spec["rendered_fields"]["PROJECT_NAME"] = "Other"
                    provenance["applied_variables"]["PROJECT_NAME"] = "Other"
                elif fault == "changed-text":
                    package["LICENSE"] += "SPDX-License-Identifier: MIT\n"
                    provenance["license_sha256"] = sha256(package["LICENSE"].encode()).hexdigest()
                else:
                    provenance["clauses"][0]["rendered_sha256"] = "0" * 64
                with self.assertRaises(DataError):
                    current._package_files(package, allow_synthetic=True)
        from tools.generated_schema import validate_generated_package
        stripped = current.package()
        del stripped["license.json"]["rendered_fields"]
        with self.assertRaisesRegex(DataError, "rendered fields"):
            validate_generated_package(stripped, Path.cwd())
        rejected = library_under_test._compose_unchecked(
            {"usage": "permit"},
            variables={"PROJECT_NAME": "Project. No warranty applies"})
        self.assertIsNone(rejected["text"])
        self.assertIn("PROJECT_NAME", rejected["unsupported"][0]["variables"])

    def test_invalid_qualified_parameter_contract_can_be_revised(self):
        governing = AttributeDefinition(
            id="governing_law", category="administration", complexity=1,
            question="Which jurisdiction should govern?",
            options=("require", "no_preference"),
            parameters={"jurisdiction": {"type": "string",
                                         "prompt": "Name the jurisdiction.",
                                         "required_when": ["require"]}})
        record = clause("named-law", "Law {{GOVERNING_LAW_JURISDICTION}}.",
                        [("governing_law", "require")])
        record["variables"] = ["GOVERNING_LAW_JURISDICTION"]
        record["variable_contracts"] = {
            "GOVERNING_LAW_JURISDICTION": {"kind": "enum", "values": ["US", "CA"]}}
        catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [record], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        current = GenerationSession((governing,), catalog,
                                    knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:administration", "specify")
        current.answer("governing_law", "require",
                       parameters={"jurisdiction": "ZZ"})
        question = current.next_question()
        self.assertEqual(question["id"], "parameter:governing_law:jurisdiction")
        self.assertEqual(question["kind"], "parameter")
        self.assertIsNone(current.package()["LICENSE"])
        current.answer(question["id"], "US")
        self.assertEqual(current.package()["LICENSE"], "Law US.\n")

    def test_stale_variable_does_not_block_valid_revised_composition(self):
        original = clause("named-permit", "Permit {{PROJECT_NAME}}.",
                          [("usage", "permit")], order=1)
        changed = clause("named-prohibit", "Prohibit {{PROJECT_NAME}}.",
                         [("usage", "prohibit")], order=1)
        plain = clause("plain-prohibit", "Prohibit use.",
                       [("usage", "prohibit")], order=2)
        for record, allowed in ((original, "OLD"), (changed, "NEW")):
            record["variables"] = ["PROJECT_NAME"]
            record["variable_contracts"] = {
                "PROJECT_NAME": {"kind": "enum", "values": [allowed]}}
        catalog = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [original, changed, plain], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        snapshot = KnowledgeSnapshot.from_fixture((definitions()[0],), [
            {"id": "one", "name": "One", "facts": {"usage": "permit"}}], revision=REVISION)
        current = GenerationSession(snapshot, catalog,
                                    knowledge_revision=REVISION,
                                    allow_synthetic=True)
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("variable:PROJECT_NAME", "OLD")
        self.assertEqual(current.package()["LICENSE"], "Permit OLD.\n")
        current.revise("usage", "prohibit")
        self.assertEqual(current.package()["LICENSE"], "Prohibit use.\n")
        self.assertEqual(current.variables["PROJECT_NAME"], "OLD")
        self.assertNotIn("rendered_fields", current.compare_profile("one"))

    def test_rendered_file_preview_preserves_full_data_and_escapes_terminal_controls(self):
        from tools.licensing_cli import _rendered_field_lines

        fields = {"COVERED_ROWS": "a.py\nsrc/b.py\nthird.py\nfourth.py", "RECIPIENT_ID": "A\x1bB"}
        report = {"rendered_fields": fields, "license_sha256": "a" * 64}
        before = encode(report)
        text = "\n".join(_rendered_field_lines(report))
        self.assertIn("release root (4)", text)
        self.assertIn("src/b.py", text)
        self.assertIn("1 more. See the full list in LICENSE.", text)
        self.assertNotIn("fourth.py", text)
        self.assertIn(r"A\u001bB", text)
        self.assertEqual(before, encode(report))
        self.assertFalse(_rendered_field_lines({"rendered_fields": fields}))

    def test_disjoint_clause_scopes_do_not_intersect_variable_contracts(self):
        us = clause("us-use", "US {{PROJECT_NAME}}.", [("usage", "permit")])
        eu = clause("eu-use", "EU {{PROJECT_NAME}}.", [("usage", "permit")])
        for record, jurisdiction, value in ((us, "US", "USPROJECT"),
                                            (eu, "EU", "EUPROJECT")):
            record["variables"] = ["PROJECT_NAME"]
            record["variable_contracts"] = {
                "PROJECT_NAME": {"kind": "enum", "values": [value]}}
            record["applicability"] = {"jurisdiction": jurisdiction}
        checked = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [us, eu], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        for jurisdiction, value in (("US", "USPROJECT"), ("EU", "EUPROJECT")):
            with self.subTest(jurisdiction=jurisdiction):
                rendered = checked.compose({"usage": "permit"},
                                           context={"jurisdiction": jurisdiction},
                                           variables={"PROJECT_NAME": value})
                self.assertEqual(rendered["text"],
                                 f"{jurisdiction} {value}.\n")
        rejected = checked.compose({"usage": "permit"}, context={"jurisdiction": "US"},
                                   variables={"PROJECT_NAME": "EUPROJECT"})
        self.assertIsNone(rejected["text"])
        self.assertIn("PROJECT_NAME", rejected["unsupported"][0]["variables"])
        current = GenerationSession((definitions()[0],), checked,
                                    knowledge_revision=REVISION,
                                    allow_synthetic=True,
                                    context={"jurisdiction": "US"})
        current.answer("category:usage", "specify")
        current.answer("usage", "permit")
        current.answer("variable:PROJECT_NAME", "USPROJECT")
        self.assertEqual(current.package()["LICENSE"], "US USPROJECT.\n")
        update = current.revise_context({"jurisdiction": "EU"})
        self.assertEqual(update["cleared_answers"], ["variable:PROJECT_NAME"])
        self.assertEqual(update["next_question"]["id"], "variable:PROJECT_NAME")
        self.assertIsNone(current.package()["LICENSE"])
        current.answer("variable:PROJECT_NAME", "EUPROJECT")
        self.assertEqual(current.package()["LICENSE"], "EU EUPROJECT.\n")
        missing = current.revise_context({})["next_question"]
        self.assertEqual(missing["missing_context"], ["jurisdiction"])
        self.assertNotIn("mismatched_context", missing)
        different = current.revise_context({"jurisdiction": "other"})["next_question"]
        self.assertEqual(different["mismatched_context"], ["jurisdiction"])
        self.assertNotIn("missing_context", different)
        self.assertIsNone(current.package()["LICENSE"])

    def test_dependency_reports_every_invalid_variable_deterministically(self):
        primary = clause("primary", "Permit {{FIRST}}.",
                         [("usage", "permit")], requires=("dependent",))
        dependent = clause("dependent", "Limit {{SECOND}}.",
                           [("warranty", "require")])
        for record, name in ((primary, "FIRST"), (dependent, "SECOND")):
            record["variables"] = [name]
            record["variable_contracts"] = {
                name: {"kind": "enum", "values": ["VALID"]}}
        checked = ClauseLibrary(
            {"schema_version": "1.0.0", "knowledge_revision": REVISION,
             "clauses": [primary, dependent], "rules": []},
            selected_claims=SELECTED, synthetic=True)
        for _ in range(3):
            rejected = checked.compose(
                {"usage": "permit", "warranty": "require"},
                variables={"FIRST": "BAD", "SECOND": "BAD"})
            self.assertIsNone(rejected["text"])
            self.assertEqual(rejected["unsupported"][0]["variables"],
                             ["FIRST", "SECOND"])

    def test_explicit_variable_contract_is_part_of_clause_fingerprint(self):
        record = clause("named-use", "Recipients may run {{PROJECT_NAME}}.",
                        [("usage", "permit")])
        record["variables"] = ["PROJECT_NAME"]
        record["variable_contracts"] = {
            "PROJECT_NAME": {"kind": "identifier-token", "max_length": 7}}
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        constrained = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        current = GenerationSession(definitions(), constrained,
                                    knowledge_revision=REVISION, allow_synthetic=True)
        for category in current.categories:
            current.answer(f"category:{category}",
                           "specify" if category == "usage" else "no_preference")
        current.answer("usage", "permit")
        with self.assertRaisesRegex(ClauseError, "single identifier token"):
            current.answer("variable:PROJECT_NAME", "Project-One")
        current.answer("variable:PROJECT_NAME", "Project")
        self.assertEqual(current.package()["LICENSE"], "Recipients may run Project.\n")
        broader = {**record, "variable_contracts": {
            "PROJECT_NAME": {"kind": "identifier-token", "max_length": 80}}}
        other = ClauseLibrary({**data, "clauses": [broader]},
                              selected_claims=SELECTED, synthetic=True)
        self.assertNotEqual(constrained.clauses["named-use"]["record_sha256"],
                            other.clauses["named-use"]["record_sha256"])

    def test_variable_cannot_introduce_unresolved_placeholder(self):
        record = clause("named-use", "Recipients may run {{PROJECT_NAME}}.",
                        [("usage", "permit")])
        record["variables"] = ["PROJECT_NAME"]
        data = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [record], "rules": []}
        checked = ClauseLibrary(data, selected_claims=SELECTED, synthetic=True)
        rejected = checked.compose({"usage": "permit"},
                                   variables={"PROJECT_NAME": "{{RECIPIENT}}"})
        self.assertIsNone(rejected["text"])
        self.assertIn("PROJECT_NAME", rejected["unsupported"][0]["variables"])

    def test_live_definitions_with_empty_qualified_library_report_unsupported(self):
        root = Path(__file__).resolve().parents[1]
        shared = load_definitions(root / "licensing/attributes/v1.json")
        data = json.loads((root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
        current = GenerationSession(shared, unqualified_shipped_library(data),
                                    knowledge_revision=data["knowledge_revision"])
        for category in current.categories:
            current.answer(f"category:{category}", "no_preference")
        package = current.package()
        self.assertEqual(package["status"], "unsupported")
        self.assertIsNone(package["LICENSE"])
        self.assertEqual(current.next_question()["kind"], "unsupported")


if __name__ == "__main__":
    unittest.main()
