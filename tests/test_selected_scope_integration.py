"""Selection behavior for the scoped GPL and OpenLDAP claims when selected.

This tests projection and question semantics; pinned SCES CI qualifies the payload.
"""

import json
from pathlib import Path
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
        selected = json.loads((release / "claims.json").read_bytes())
        if publication["release"] == "bulk-protected-integration-0-2-71":
            self.assertEqual(len(selected), 2019)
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
        cls.gpl_id = next(row["claim"]["subject"][2:] for row in selected
                          if row["claim"]["id"].startswith("gnu-gpl"))
        cls.oldap_id = next(row["claim"]["subject"][2:] for row in selected
                            if row["claim"]["id"].startswith("oldap"))
        report = json.loads((release / "qualification.json").read_bytes())
        selected_refs = {(row["claim"]["id"], row["claim"]["revision"])
                         for row in rows}
        entities = []
        for item in selected:
            identifier = item["claim"]["subject"][2:]
            path = ROOT / "registry/entities" / identifier[:2] / f"{identifier}.json"
            entity = json.loads(path.read_bytes())
            entity["crosswalks"] = [crosswalk for crosswalk in entity["crosswalks"]
                                    if (crosswalk["claim"]["id"],
                                        crosswalk["claim"]["revision"]) in selected_refs]
            entities.append(entity)
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        cls.snapshot = KnowledgeSnapshot._from_pinned_export(
            {"release": report, "entities": entities, "claims": selected},
            definitions)

    def test_generic_interactive_answers_leave_supported_fact_conditional(self):
        for candidate in self.snapshot.candidates:
            for attribute_id in candidate.facts:
                session = SelectionSession(self.snapshot)
                session.answer(attribute_id, "conditional", strength="mandatory")
                evaluation = next(item for item in session.inspect_candidates()
                                  if item["id"] == candidate.id)["evaluations"][attribute_id]
                self.assertEqual(evaluation["outcome"], "conditional", candidate.name)

    def test_selected_openldap_notice_keeps_its_scope_and_other_facts_unknown(self):
        notice = next(candidate for candidate in self.snapshot.candidates
                      if candidate.id == self.oldap_id)
        fact = notice.facts["preserve_copyright_notice"][0]
        self.assertEqual(fact.state, "conditional")
        self.assertEqual(fact.applicability["activity"], "redistribute-source")
        self.assertEqual(fact.applicability["material"],
                         "covered-software-and-associated-documentation")
        session = SelectionSession(self.snapshot)
        session.answer("preserve_copyright_notice", "conditional", strength="mandatory",
                       conditions=fact.conditions)
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"]["preserve_copyright_notice"]
        self.assertEqual(evaluation["outcome"], "conditional")
        session.revise("preserve_copyright_notice", "conditional", strength="mandatory",
                       conditions=fact.conditions, context=dict(fact.applicability))
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"]["preserve_copyright_notice"]
        self.assertEqual(evaluation["outcome"], "supported")
        session.answer("commercial_use", "permit", strength="mandatory")
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == notice.id)["evaluations"]["commercial_use"]
        self.assertEqual(evaluation["outcome"], "unknown")

    def test_gpl_expression_is_required_before_a_supported_patent_match(self):
        patent = next(candidate for candidate in self.snapshot.candidates
                      if candidate.id == self.gpl_id)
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
        self.assertEqual(evaluation["outcome"], "conditional")
        self.assertEqual(session.next_question()["dimension"], "representation")
        session.answer_applicability("patent_grant", "representation", "publisher-plain-text")
        evaluation = next(item for item in session.inspect_candidates()
                          if item["id"] == patent.id)["evaluations"]["patent_grant"]
        self.assertEqual(evaluation["outcome"], "supported")



if __name__ == "__main__":
    unittest.main()
