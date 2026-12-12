"""Selection behavior for the scoped GPL and OpenLDAP claims when selected.

This tests projection and question semantics; pinned SCES CI qualifies the payload.
"""

import json
from pathlib import Path
import subprocess
import unittest

from tools.licensing_framework import KnowledgeSnapshot, load_definitions
from tools.selection_engine import SelectionSession


ROOT = Path(__file__).resolve().parent.parent
CLAIM_IDS = {
    "gnu-gpl-3-0-contributor-patent-normalized-attribute",
    "oldap-2-8-source-notice-normalized-attribute",
}


class ActiveReleaseBoundaryTests(unittest.TestCase):
    def test_pre_engine_publication_selects_no_licensing_fact(self):
        publication = json.loads((ROOT / "sces/publication.json").read_bytes())
        release = ROOT / "sces/releases" / publication["release"]
        report = json.loads((release / "qualification.json").read_bytes())
        selected = json.loads((release / "claims.json").read_bytes())
        listing = subprocess.check_output([
            "git", "-C", str(ROOT), "ls-tree", "-r", "--name-only",
            report["source_commit"], "--", "licensing/attributes/v1.json",
        ])
        if not listing.strip():
            self.assertFalse(any("licensing-attribute" in row["claim"]["scope"]
                                 for row in selected))


class SelectedScopeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        publication = json.loads((ROOT / "sces/publication.json").read_bytes())
        release = ROOT / "sces/releases" / publication["release"]
        rows = json.loads((release / "claims.json").read_bytes())
        selected = [row for row in rows if row["claim"]["id"] in CLAIM_IDS]
        if {row["claim"]["id"] for row in selected} != CLAIM_IDS:
            raise unittest.SkipTest("scoped GPL and OpenLDAP facts are not selected in the active release")
        report = json.loads((release / "qualification.json").read_bytes())
        entities = [{
            "id": row["claim"]["subject"][2:],
            "name": row["claim"]["id"], "kind": "license", "state": "active",
            "identity_scope": {"edition": row["claim"]["scope"]["edition"]},
            "crosswalks": [],
        } for row in selected]
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        cls.snapshot = KnowledgeSnapshot._from_pinned_export(
            {"release": report, "entities": entities, "claims": selected},
            definitions)

    def test_generic_interactive_answers_leave_both_claims_conditional(self):
        for candidate in self.snapshot.candidates:
            attribute_id = next(iter(candidate.facts))
            session = SelectionSession(self.snapshot)
            session.answer(attribute_id, "conditional", strength="mandatory")
            evaluation = next(item for item in session.inspect_candidates()
                              if item["id"] == candidate.id)["evaluations"][attribute_id]
            self.assertEqual(evaluation["outcome"], "conditional", candidate.name)

    def test_explicit_material_mismatch_and_unsupported_representation(self):
        notice = next(candidate for candidate in self.snapshot.candidates
                      if "oldap" in candidate.name)
        attribute_id = "preserve_copyright_notice"
        fact = notice.facts[attribute_id][0]
        session = SelectionSession(self.snapshot)
        session.answer(attribute_id, "conditional", strength="mandatory",
                       conditions=fact.conditions, context=dict(fact.applicability))
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"][attribute_id]
        self.assertEqual(evaluation["outcome"], "supported")
        session.revise(attribute_id, "conditional", conditions=fact.conditions,
                       context={**fact.applicability, "territory": "some-jurisdiction"})
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"][attribute_id]
        self.assertEqual(evaluation["outcome"], "unknown")
        session.revise(attribute_id, "conditional", context={
            **fact.applicability, "representation": "source"})
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"][attribute_id]
        self.assertEqual(evaluation["outcome"], "unknown")
        session.revise(attribute_id, "conditional", conditions=fact.conditions,
                       context={**fact.applicability, "expression": "GPL-3.0-only"})
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"][attribute_id]
        self.assertEqual(evaluation["outcome"], "unknown")
        session.revise(attribute_id, "conditional", context={"material": "software"})
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"][attribute_id]
        self.assertEqual(evaluation["outcome"], "inapplicable")

    def test_gpl_expression_is_required_before_a_supported_patent_match(self):
        patent = next(candidate for candidate in self.snapshot.candidates
                      if "gnu-gpl" in candidate.name)
        fact = patent.facts["patent_grant"][0]
        session = SelectionSession(self.snapshot)
        session.answer("patent_grant", "conditional", strength="mandatory",
                       conditions=fact.conditions,
                       context={key: value for key, value in fact.applicability.items()
                                if key != "expression"})
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == patent.id)["evaluations"]["patent_grant"]
        self.assertEqual(evaluation["outcome"], "conditional")
        question = session.next_question()
        self.assertEqual(question["dimension"], "expression")
        self.assertIn("GPL-3.0-only", question["options"])
        session.answer_applicability("patent_grant", "expression", "GPL-3.0-only")
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == patent.id)["evaluations"]["patent_grant"]
        self.assertEqual(evaluation["outcome"], "supported")

    def test_excluded_notice_candidate_can_revise_its_own_applicability(self):
        notice = next(candidate for candidate in self.snapshot.candidates
                      if "oldap" in candidate.name)
        fact = notice.facts["preserve_copyright_notice"][0]
        session = SelectionSession(self.snapshot)
        session.answer("preserve_copyright_notice", "explicit_absence",
                       strength="mandatory", context=dict(fact.applicability))
        before = next(item for item in session.inspect_candidates()
                      if item["id"] == notice.id)
        self.assertEqual(before["tier"], "excluded")
        session.answer_applicability("preserve_copyright_notice", "activity", "other")
        after = next(item for item in session.inspect_candidates()
                     if item["id"] == notice.id)
        self.assertEqual(after["tier"], "unresolved")


if __name__ == "__main__":
    unittest.main()
