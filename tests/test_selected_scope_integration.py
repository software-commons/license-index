"""Selection behavior for the scoped GPL and OpenLDAP claims when selected.

This tests projection and question semantics; pinned SCES CI qualifies the payload.
"""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.clause_library import ClauseLibrary
from tools.clause_records import assemble_clause_catalog
from tools.distribution import licensing_catalog_bytes, qualified_export
from tools.generation_engine import GenerationError, GenerationSession
from tools.licensing_framework import KnowledgeSnapshot, load_attribute_bindings, load_definitions
from tools.qualification import _exact_file, _read_pinned_claims, _report
from tools.records import Catalog, DataError
from tools.selection_engine import SelectionSession
from publication_fixture import withdrawn_report


ROOT = Path(__file__).resolve().parent.parent
CLAIM_IDS = {
    "gnu-gpl-3-0-contributor-patent-normalized-attribute",
    "oldap-2-8-source-notice-normalized-attribute",
}


class ActiveReleaseBoundaryTests(unittest.TestCase):
    def test_pre_engine_publication_selects_no_licensing_fact(self):
        if withdrawn_report(ROOT) is not None:
            from tools.licensing_cli import load_knowledge
            with self.assertRaisesRegex(DataError, "offline bundles need a checked qualified snapshot"):
                load_knowledge(Catalog(ROOT), None)
            return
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
        # Keep exercising the same immutable observations after withdrawal.
        # Only the active path reads a selection.
        report = withdrawn_report(ROOT)
        if report is None:
            publication = json.loads((ROOT / "sces/publication.json").read_bytes())
            report = _report(ROOT, publication["release"])
        rows = _read_pinned_claims(report, lambda path: _exact_file(ROOT / path))
        selected = [row for row in rows if row["claim"]["id"] in CLAIM_IDS]
        cls.legacy = {row["claim"]["id"] for row in selected} == CLAIM_IDS
        if not cls.legacy:
            if report["release"] == "bulk-protected-integration-0-2-71":
                raise unittest.SkipTest("pre-engine publication has no licensing facts")
            # Resolve the editions through the same reviewed mappings used in
            # production. A replacement claim ID must not disable these tests.
            catalog = Catalog(ROOT)
            frozen = licensing_catalog_bytes(catalog, report)
            revision = json.loads(frozen["licensing/clauses/v1.json"])["knowledge_revision"]
            exported = qualified_export(catalog, report, rows)
            cls.snapshot = KnowledgeSnapshot._from_pinned_export(
                exported,
                load_definitions(frozen["licensing/attributes/v1.json"]),
                bindings=load_attribute_bindings(frozen["licensing/attribute-bindings/v1.json"],
                                                 revision, selected_claims=rows),
                bindings_reviewed=True, catalog_revision=revision,
                question_vocabulary_qualification="frozen-source-unselected")
            header = "licensing/clauses/v1.json"
            records = {key: value for key, value in frozen.items()
                       if key.startswith("licensing/clauses/") and key != header}
            cls.library = ClauseLibrary(assemble_clause_catalog(frozen[header], records),
                                        selected_claims=rows, eligible_entities=exported["entities"])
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
            if identifier == cls.oldap_id:
                cls.notice_revision = item["claim"]["scope"]["revision"]
                cls.entity_revision = entity["identity_scope"]["revision"]
            entities.append(entity)
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        cls.snapshot = KnowledgeSnapshot._from_pinned_export(
            {"release": report, "entities": entities, "claims": selected},
            definitions)

    def test_selected_v23_package_matches_frozen_text_and_requires_fresh_confirmation(self):
        """Consumer rehearsal with fictitious input. No assertion of real ownership."""
        if self.legacy:
            self.skipTest("legacy selection predates the v23 package")
        context = {"activity": "copyright-use-and-distribution-with-coverage-statement",
                   "material": "one-offeror-entire-file-release-with-complete-copyright-authority",
                   "representation": "controlled-git-source-candidate",
                   "rights-holder": "requesting-individual-owner-to-rights-held"}
        session = GenerationSession(self.snapshot, self.library, context=context)
        choices = {key: "permit" for key in (
            "use_software", "commercial_use", "commercial_redistribution", "modify_software",
            "share_modifications", "redistribute_source", "redistribute_binary", "copyright_grant")}
        choices.update({key: "require" for key in (
            "provide_coverage_statement", "provide_license_text_with_copies",
            "warranty_disclaimer", "liability_limit")})
        fields = {"OFFEROR_NAME": "ExampleOwner", "RELEASE_ID": "release_1",
                  "COVERED_ROWS": "src/main.py\nsrc/util.py"}
        asked = set()
        guided = set()
        while True:
            question = session.next_question()
            self.assertIsNotNone(question)
            key = question["id"]
            for link in question.get("wording_links", ()):
                self.assertEqual(choices[link["attribute"]], link["decision"])
                for earlier in link["linked_to"]:
                    self.assertIn(earlier["attribute"], asked)
                    self.assertEqual(choices[earlier["attribute"]], earlier["decision"])
                if question["kind"] == "attribute":
                    self.assertEqual(link["attribute"], key)
                    guided.add(key)
            self.assertNotIn(key, asked)
            asked.add(key)
            if question["kind"] == "attestation":
                break
            if question["kind"] == "category":
                answer = "specify"
            elif question["kind"] == "variable":
                answer = fields[question["variable"]]
            else:
                self.assertEqual(question["kind"], "attribute")
                answer = choices.get(key, "no_preference")
            session.answer(key, answer)
        self.assertTrue(choices.keys() <= asked)
        self.assertTrue({"warranty_disclaimer", "liability_limit"} <= guided)
        self.assertGreaterEqual(len(guided), 11)
        self.assertIsNone(session.preview_archive()[1])
        basis = question["basis_sha256"]
        session.answer(key, "confirm", basis_sha256=basis)
        package, digest = session.preview_archive()
        self.assertEqual(package["status"], "ready")
        checkpoint = session.checkpoint()
        self.assertNotIn("attestations", checkpoint)
        restored = GenerationSession.from_checkpoint(self.snapshot, self.library, checkpoint)
        self.assertIsNone(restored.preview_archive()[1])
        prompt = restored.next_question()
        self.assertEqual(prompt["kind"], "attestation")
        restored.answer(prompt["id"], "confirm", basis_sha256=prompt["basis_sha256"])
        self.assertEqual(restored.preview_archive(), (package, digest))
        self.assertEqual(package["license.json"]["rendered_fields"], fields)
        source = ROOT / "sces/artifacts/original-minimal-v23"
        expected = b"\n".join((source / name).read_bytes() for name in (
            "01-grant.txt", "02-risk.txt", "03-coverage-template.txt"))
        for name, value in fields.items():
            expected = expected.replace(("{{" + name + "}}").encode(), value.encode())
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve(strict=True) / "draft.zip"
            session.install_archive(path, expected_sha256=digest)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)
            with ZipFile(path) as archive:
                self.assertCountEqual(archive.namelist(), [
                    "LICENSE", "license.json", "provenance.json", "summary.txt", "review.json"])
                self.assertEqual(archive.read("LICENSE"), expected)
                self.assertEqual(json.loads(archive.read("license.json")), package["license.json"])
            session.revise("variable:COVERED_ROWS", "src/main.py")
            with self.assertRaisesRegex(GenerationError, "basis changed"):
                session.answer(key, "confirm", basis_sha256=basis)
            self.assertIsNone(session.preview_archive()[1])
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)

    def test_generic_interactive_answers_leave_supported_fact_conditional(self):
        for identifier, attribute_id in ((self.gpl_id, "patent_grant"),
                                         (self.oldap_id, "preserve_copyright_notice")):
            with self.subTest(candidate=identifier):
                session = SelectionSession(self.snapshot)
                session.answer(attribute_id, "conditional", strength="mandatory")
                evaluation = session.assess_candidate(identifier)["candidate"]["evaluations"][attribute_id]
                expected = "unknown" if self.legacy and identifier == self.oldap_id else "conditional"
                self.assertEqual(evaluation["outcome"], expected)

    def test_selected_openldap_notice_keeps_its_scope_and_other_facts_unknown(self):
        notice = next(candidate for candidate in self.snapshot.candidates
                      if candidate.id == self.oldap_id)
        if self.legacy:
            # The historical source notice and registry identify different revisions.
            self.assertNotEqual(self.notice_revision, self.entity_revision)
            self.assertFalse(notice.facts)
            return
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
        # A condition match cannot fill an extra dimension requested by the
        # caller. An explicitly different representation cannot match either.
        for key in ("representation", "additional-scope"):
            with self.subTest(dimension=key):
                session.revise("preserve_copyright_notice", "conditional",
                               context={**fact.applicability, key: "unbound"})
                evaluation = session.assess_candidate(notice.id)["candidate"]["evaluations"][
                    "preserve_copyright_notice"]
                bound = key in fact.scope or key in fact.applicability
                self.assertEqual(evaluation["outcome"], "inapplicable" if bound else "unknown")
        session.revise("preserve_copyright_notice", "conditional", context=dict(fact.applicability))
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
        # Both records identify the inspected publisher text separately
        # from the applicability dimensions of the patent grant.
        self.assertEqual(fact.scope["representation"], "publisher-plain-text")
        self.assertNotIn("representation", fact.applicability)
        self.assertRegex(fact.scope["provenance"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual(evaluation["outcome"], "supported")
        session.revise("patent_grant", "conditional", strength="mandatory",
                       conditions=fact.conditions,
                       context={**fact.applicability, "expression": "GPL-3.0-only",
                                "representation": "publisher-legal-code-html"})
        assessment = session.assess_candidate(patent.id)
        self.assertEqual(assessment["candidate"]["evaluations"]["patent_grant"]["outcome"],
                         "inapplicable")
        session.revise("patent_grant", "conditional", strength="mandatory",
                       conditions=fact.conditions,
                       context={**fact.applicability, "expression": "GPL-3.0-or-later",
                                "representation": "publisher-plain-text"})
        assessment = session.assess_candidate(patent.id)
        self.assertEqual(assessment["candidate"]["evaluations"]["patent_grant"]["outcome"],
                         "inapplicable")



if __name__ == "__main__":
    unittest.main()
