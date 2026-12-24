"""Check that the active selected report can be consumed by both engines."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from tools.distribution import (licensing_projection_artifacts,
                                qualified_export)
from tools.licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                       load_definitions)
from tools.qualification import _exact_file, _read_pinned_claims, _report
from tools.records import Catalog, DataError
from tools.selection_engine import SelectionSession
from publication_fixture import withdrawn_report


ROOT = Path(__file__).resolve().parent.parent


def _historical_inputs(number):
    """Keep claims, vocabulary and entity identities on the same frozen revision."""
    release = f"sces/releases/adaptive-qualification-0-2-{number}"
    names = ("licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
             "licensing/clauses/v1.json")
    archive = Path(__file__).with_name("frozen-profile-projections.zip")
    if (ROOT / release).exists():
        report = json.loads((ROOT / release / "qualification.json").read_bytes())
        claims = (ROOT / release / "claims.json").read_bytes()
        source = report["source_commit"]
        data = subprocess.check_output(["git", "--no-replace-objects", "-C", str(ROOT), "archive",
                                        "--format=zip", source, "--", "registry/entities", *names])
        with ZipFile(BytesIO(data)) as frozen:
            questions = {name: frozen.read(name) for name in names}
            entities = {Path(name).stem: json.loads(frozen.read(name)) for name in frozen.namelist()
                        if name.startswith("registry/entities/") and name.endswith(".json")}
    else:
        # The corrected predecessor line never included these two releases.
        # Its test fixture is separate from the publication and qualification ledger.
        data = archive.read_bytes()
        expected = "e650409d592bf9a899101c3a208b098c23148b449862797cd7b7e038ed462ec6"
        if sha256(data).hexdigest() != expected:
            raise ValueError("unexpected historical projection archive")
        with ZipFile(BytesIO(data)) as frozen:
            report = json.loads(frozen.read(release + "/qualification.json"))
            claims = frozen.read(release + "/claims.json")
            questions = {name: frozen.read(name) for name in names}
            entities = json.loads(frozen.read("entities.json"))
    expected_source = {"85": "cafeed16a96f980de11532d64a1c0a865ffeca58",
                       "86": "f052211a72631792738ea8cecb037be32a0d6549"}
    if report["source_commit"] != expected_source[number]:
        raise ValueError("unexpected historical profile source")
    if report["artifacts"] != [{"path": release + "/claims.json", "sha256": sha256(claims).hexdigest()}]:
        raise ValueError("historical claims differ from the frozen report")
    return report, json.loads(claims), SimpleNamespace(entities=entities), questions


class ActiveLicensingProjectionTests(unittest.TestCase):
    def test_selected_claims_form_a_consumable_projection(self):
        report = withdrawn_report(ROOT)
        if report is None:
            publication = json.loads((ROOT / "sces/publication.json").read_bytes())
            report = _report(ROOT, publication["release"])
            self.assertEqual(report["release"], publication["release"])
            self.assertEqual(report["claims"], publication["claims"])
        else:
            # No active export. Still exercise consumer compatibility on the
            # archived payload, just as for the frozen profile fixtures below.
            with self.assertRaisesRegex(DataError, "no active SCES-qualified release"):
                qualified_export(Catalog(ROOT), None, [])
        claims = _read_pinned_claims(report, lambda path: _exact_file(ROOT / path))
        self.assertEqual(report["outcome"], "structure-and-recorded-review-qualified")

        # This is a consumer compatibility test, not a replacement for pinned
        # SCES validation of the report and its source evidence.
        artifacts = licensing_projection_artifacts(Catalog(ROOT), report, claims)
        snapshot = json.loads(artifacts["licensing/qualified-snapshot-v1.json"])
        definitions = json.loads((ROOT / "licensing/attributes/v1.json").read_bytes())
        entities = json.loads(artifacts["licensing/qualified-entities-v1.json"])
        self.assertEqual(len(snapshot["definitions"]), len(definitions["attributes"]))
        self.assertEqual(len(snapshot["candidates"]), sum(
            item["kind"] == "license" and item["state"] == "active"
            for item in entities
        ))
        self.assertEqual(snapshot["revision"], report["release"])

    def test_frozen_profile_scopes_distinguish_editions_without_inventing_support(self):
        # Consumer behavior on an immutable selected release. The pinned SCES
        # validator separately qualifies its claims and original source traces.
        report, claims, catalog, source = _historical_inputs("85")
        self.assertEqual(report["outcome"], "structure-and-recorded-review-qualified")
        revision = json.loads(source["licensing/clauses/v1.json"])["knowledge_revision"]
        snapshot = KnowledgeSnapshot._from_pinned_export(
            qualified_export(catalog, report, claims),
            load_definitions(source["licensing/attributes/v1.json"]),
            bindings=load_attribute_bindings(
                source["licensing/attribute-bindings/v1.json"], revision,
                selected_claims=claims),
            bindings_reviewed=True,
            question_vocabulary_qualification="frozen-source-unselected",
        )
        self.assertEqual(len(snapshot.candidates), 542)
        profile_session = SelectionSession(snapshot)
        self.assertEqual(profile_session.progress()["candidates_without_decision_facts"], 506)
        for candidate_id, selected_count in (
            ("6d40c30920c5434180c57b6427650087", 20),
            ("54669bcd564c48e2a4dbabb63ab115c5", 21),
        ):
            profile = profile_session.inspect_profile(candidate_id)
            self.assertEqual(profile["attribute_count"], 33)
            self.assertEqual(profile["fact_bearing_attribute_count"], selected_count)
            self.assertEqual(profile["missing_fact_count"], 33 - selected_count)
            self.assertEqual(profile["knowledge_qualification"], "selected-sces")
        scenarios = (
            ("promotional_name_use", None,
             {"activity": "endorse-or-promote-derived-products",
              "edition": "bsd-3-clause-documentary-notice",
              "material": "covered-holder-or-contributor-names",
              "representation": "osi-api-rendered-notice"},
             "3-Clause BSD License in the OSI publication record",
             "2-Clause BSD License in the OSI publication record", "unknown"),
            ("source_disclosure", "redistribute_binary",
             {"activity": "distribute-program-any-form", "edition": "epl-20",
              "material": "program-any-form",
              "representation": "publisher-english-plaintext"},
             "Eclipse Public License 2.0",
             "2-Clause BSD License in the OSI publication record", "inapplicable"),
        )
        for attribute, parent, context, excluded, retained, retained_outcome in scenarios:
            with self.subTest(attribute=attribute):
                session = SelectionSession(snapshot)
                if parent:
                    self.assertEqual(session.answer(parent, "permit")["candidate_count"], 542)
                self.assertEqual(session.answer(
                    attribute, "explicit_absence", strength="mandatory",
                    context=context)["candidate_count"], 541)
                candidates = {item["name"]: item for item in session.inspect_candidates()}
                self.assertEqual(candidates[excluded]["tier"], "excluded")
                self.assertEqual(candidates[excluded]["evaluations"][attribute]["outcome"],
                                 "conflict")
                self.assertEqual(candidates[retained]["evaluations"][attribute]["outcome"],
                                 retained_outcome)
                self.assertFalse(session.result()["unique"])
                self.assertEqual(session.revise(attribute, "no_preference")["candidate_count"],
                                 542)

    def test_selected_zero_bsd_profile_keeps_textual_omissions_uncertain(self):
        report, claims, catalog, source = _historical_inputs("86")
        revision = json.loads(source["licensing/clauses/v1.json"])["knowledge_revision"]
        snapshot = KnowledgeSnapshot.from_qualified_export(
            qualified_export(catalog, report, claims),
            load_definitions(source["licensing/attributes/v1.json"]),
            bindings=load_attribute_bindings(
                source["licensing/attribute-bindings/v1.json"], revision,
                selected_claims=claims),
            bindings_reviewed=True,
        )
        session = SelectionSession(snapshot)
        candidate_id = "c71876510257424daab2cc77a832ed6d"
        profile = session.inspect_profile(candidate_id)
        self.assertEqual(profile["attribute_count"], 33)
        self.assertEqual(profile["fact_bearing_attribute_count"], 33)
        self.assertEqual(profile["substantive_fact_attribute_count"], 14)
        self.assertEqual(profile["textual_omission_attribute_count"], 19)
        self.assertEqual(profile["missing_fact_count"], 0)
        self.assertEqual(profile["scoped_fact_count"], 33)
        session.answer("give_attribution", "require", strength="mandatory")
        candidate = next(item for item in session.inspect_candidates()
                         if item["id"] == candidate_id)
        self.assertEqual(candidate["evaluations"]["give_attribution"]["outcome"],
                         "unknown")
        self.assertNotEqual(candidate["tier"], "excluded")


if __name__ == "__main__":
    unittest.main()
