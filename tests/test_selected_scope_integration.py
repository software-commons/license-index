"""Selection behavior for the exact two claims in the proposed 0.2.72 payload.

This tests projection and question semantics; pinned SCES CI qualifies the payload.
"""

import json
from pathlib import Path
import unittest

from tools.licensing_framework import KnowledgeSnapshot, load_definitions
from tools.selection_engine import SelectionSession


ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "sces/releases/adaptive-attribute-reference-0-2-72"
CLAIM_IDS = {
    "gnu-gpl-3-0-contributor-patent-normalized-attribute",
    "oldap-2-8-source-notice-normalized-attribute",
}


class SelectedScopeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads((RELEASE / "qualification.json").read_bytes())
        rows = json.loads((RELEASE / "claims.json").read_bytes())
        selected = [row for row in rows if row["claim"]["id"] in CLAIM_IDS]
        assert {row["claim"]["id"] for row in selected} == CLAIM_IDS
        entities = [{
            "id": row["claim"]["subject"][2:],
            "name": row["claim"]["id"], "kind": "license", "state": "active",
            "identity_scope": {"edition": row["claim"]["scope"]["edition"]},
            "crosswalks": [],
        } for row in selected]
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        cls.snapshot = KnowledgeSnapshot.from_qualified_export(
            {"release": report, "entities": entities, "claims": selected},
            definitions, validated=True)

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


if __name__ == "__main__":
    unittest.main()
