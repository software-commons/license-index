"""Selection behavior for the scoped GPL and OpenLDAP claims when selected.

This tests projection and question semantics; pinned SCES CI qualifies the payload.
"""

import json
from pathlib import Path
import unittest

from tools.distribution import licensing_catalog_bytes, qualified_export
from tools.licensing_framework import KnowledgeSnapshot, load_attribute_bindings, load_definitions
from tools.qualification import _exact_file, _read_pinned_claims, _report
from tools.records import Catalog
from tools.selection_engine import SelectionSession


ROOT = Path(__file__).resolve().parent.parent
CLAIM_IDS = {
    "gnu-gpl-3-0-contributor-patent-normalized-attribute",
    "oldap-2-8-source-notice-normalized-attribute",
}


class ActiveReleaseBoundaryTests(unittest.TestCase):
    def test_pre_engine_publication_selects_no_licensing_fact(self):
        publication = json.loads((ROOT / "sces/publication.json").read_bytes())
        report = _report(ROOT, publication["release"])
        self.assertEqual(len(publication["claims"]), report["coverage"]["selected"])
        if publication["release"] == "bulk-protected-integration-0-2-71":
            release = ROOT / "sces/releases" / publication["release"]
            selected = json.loads((release / "claims.json").read_bytes())
            self.assertEqual(len(selected), 2019)
            self.assertFalse(any("licensing-attribute" in row["claim"]["scope"]
                                 for row in selected))


class SelectedScopeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        publication = json.loads((ROOT / "sces/publication.json").read_bytes())
        report = _report(ROOT, publication["release"])
        rows = _read_pinned_claims(report, lambda path: _exact_file(ROOT / path))
        selected = [row for row in rows if row["claim"]["id"] in CLAIM_IDS]
        cls.legacy = {row["claim"]["id"] for row in selected} == CLAIM_IDS
        if not cls.legacy:
            if publication["release"] == "bulk-protected-integration-0-2-71":
                raise unittest.SkipTest("pre-engine publication has no licensing facts")
            # Resolve the editions through the same reviewed mappings used in
            # production. A replacement claim ID must not disable these tests.
            catalog = Catalog(ROOT)
            frozen = licensing_catalog_bytes(catalog, report)
            revision = json.loads(frozen["licensing/clauses/v1.json"])["knowledge_revision"]
            cls.snapshot = KnowledgeSnapshot._from_pinned_export(
                qualified_export(catalog, report, rows),
                load_definitions(frozen["licensing/attributes/v1.json"]),
                bindings=load_attribute_bindings(frozen["licensing/attribute-bindings/v1.json"],
                                                 revision, selected_claims=rows),
                bindings_reviewed=True, catalog_revision=revision,
                question_vocabulary_qualification="frozen-source-unselected")
            cls.gpl_id, = (c.id for c in cls.snapshot.candidates if "GPL-3.0-only" in c.identifiers)
            cls.oldap_id, = (c.id for c in cls.snapshot.candidates if "OLDAP-2.8" in c.identifiers)
            return
        cls.gpl_id = next(row["claim"]["subject"][2:] for row in selected
                          if row["claim"]["id"].startswith("gnu-gpl"))
        cls.oldap_id = next(row["claim"]["subject"][2:] for row in selected
                            if row["claim"]["id"].startswith("oldap"))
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
        for identifier, attribute_id in ((self.gpl_id, "patent_grant"),
                                         (self.oldap_id, "preserve_copyright_notice")):
            with self.subTest(candidate=identifier):
                session = SelectionSession(self.snapshot)
                session.answer(attribute_id, "conditional", strength="mandatory")
                evaluation = session.assess_candidate(identifier)["candidate"]["evaluations"][attribute_id]
                self.assertEqual(evaluation["outcome"], "conditional")

    def test_selected_openldap_notice_keeps_its_scope_and_other_facts_unknown(self):
        notice = next(candidate for candidate in self.snapshot.candidates
                      if candidate.id == self.oldap_id)
        facts = notice.facts["preserve_copyright_notice"]
        fact, = (row for row in facts if row.applicability["activity"] == "redistribute-source")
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
        if not self.legacy:
            binary, = (row for row in facts if row.applicability["activity"] == "redistribute-binaries")
            self.assertNotEqual(binary.claim, fact.claim)
            session.revise("preserve_copyright_notice", "conditional", strength="mandatory",
                           conditions=binary.conditions, context=dict(binary.applicability))
            evaluation = session.assess_candidate(notice.id)["candidate"]["evaluations"]["preserve_copyright_notice"]
            self.assertEqual(evaluation["outcome"], "supported")
            self.assertEqual({item["claim"]["id"]: item["evaluation_outcome"] for item in evaluation["evidence"]},
                             {fact.claim["id"]: "inapplicable", binary.claim["id"]: "supported"})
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
        session.revise("patent_grant", "conditional", strength="mandatory",
                       conditions=fact.conditions,
                       context={**fact.applicability, "expression": "GPL-3.0-or-later",
                                "representation": "publisher-plain-text"})
        assessment = session.assess_candidate(patent.id)
        self.assertEqual(assessment["candidate"]["evaluations"]["patent_grant"]["outcome"],
                         "inapplicable")



if __name__ == "__main__":
    unittest.main()
