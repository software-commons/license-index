"""Synthetic construction check for the unselected v23 package candidate."""

import json
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO

from tools.clause_library import ClauseLibrary, ClauseError
from tools.clause_records import assemble_clause_catalog
from tools.generation_engine import GenerationSession, GenerationError
from tools.licensing_framework import AttributeDefinition
from tools.records import encode


ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "research/adaptive-engines/v23-package-candidate/records"
RULES = tuple(ROOT / "research/adaptive-engines/v23-package-candidate/rules" / name
              for name in ("original-minimal-v23-coverage-required.json",
                           "original-minimal-v23-authority-review.json",
                           "original-minimal-v23-authority-attestation.json",
                           "original-minimal-v23-whole-package.json"))


def historical_implementation(revision, row):
    """Read the pinned bytes even on a corrected history without the draft commits."""
    frozen = ROOT / "tests/frozen-implementation" / (row["sha256"] + ".blob")
    if frozen.is_file():
        return frozen.read_bytes()
    return subprocess.check_output(
        ["git", "--no-replace-objects", "show", f"{revision}:{row['path']}"], cwd=ROOT)


def fixture(*, records_dir=RECORDS, rule_paths=RULES):
    records = [json.loads((records_dir / f"original-minimal-v23-{part}.json").read_text())
               for part in ("grant", "risk", "coverage")]
    for row in records:
        row.pop("output_name", None)
        row["synthetic_entity"] = {"id": row["entity_id"], "kind": "clause",
                                   "clause_key": row["id"], "state": "active"}
    references = []
    for row in records:
        for value in row["qualifications"].values():
            references.extend(value if isinstance(value, list) else [value])
    rules = [json.loads(path.read_text()) for path in rule_paths]
    references.extend(rule["qualification"] for rule in rules)
    decisions = {item["attribute"]: item["decision"]
                 for row in records for item in row["expresses"]}
    definitions = tuple(AttributeDefinition(
        id=key, category="v23", complexity=1, question=f"Set {key}?",
        options=(decision, "no_preference")) for key, decision in decisions.items())
    library = ClauseLibrary({"schema_version": "1.0.0",
                             "knowledge_revision": "v23-synthetic-preview",
                             "clauses": records, "rules": rules, "equivalences": []},
                            selected_claims=references, synthetic=True)
    session = GenerationSession(definitions, library,
                                knowledge_revision="v23-synthetic-preview",
                                allow_synthetic=True,
                                context=records[0]["applicability"])
    session.answer("category:v23", "specify")
    for key, decision in decisions.items():
        session.answer(key, decision)
    return session


class V23PackageCandidateTests(unittest.TestCase):
    def test_canonical_projection_admits_exact_unchanged_records(self):
        projection = ROOT / "research/adaptive-engines/v23-production-admission"
        manifest = json.loads((projection / "MANIFEST.json").read_bytes())
        predecessor = manifest["predecessor"]
        self.assertEqual(sha256((ROOT / predecessor["path"]).read_bytes()).hexdigest(),
                         predecessor["sha256"])
        production = {}
        for row in manifest["records_and_rules"]:
            source = (ROOT / row["research_path"]).read_bytes()
            canonical = (ROOT / row["canonical_path"]).read_bytes()
            self.assertEqual(sha256(source).hexdigest(), row["research_sha256"])
            self.assertEqual(sha256(canonical).hexdigest(), row["canonical_sha256"])
            self.assertEqual(json.loads(source), json.loads(canonical))
            self.assertEqual(encode(json.loads(canonical)), canonical)
            production[row["production_path"]] = canonical
        catalog = assemble_clause_catalog(
            (ROOT / "licensing/clauses/v1.json").read_bytes(), production)
        self.assertEqual((len(catalog["clauses"]), len(catalog["rules"])), (3, 4))
        original = ROOT / "research/adaptive-engines/v23-full-package-qualification"
        sessions = [fixture(records_dir=folder / "records",
                            rule_paths=tuple(sorted((folder / "rules").glob("*.json"))))
                    for folder in (original, projection)]
        for session in sessions:
            session.answer("variable:OFFEROR_NAME", "ExampleOwner")
            session.answer("variable:RELEASE_ID", "release_1")
            session.answer("variable:COVERED_ROWS", "src/main.py")
            session.answer("attestation:original-minimal-v23-authority-attestation",
                           "confirm")
        self.assertEqual(sessions[0].package()["LICENSE"], sessions[1].package()["LICENSE"])

    def test_successor_supporting_coverage_unit_renders_without_claiming_a_duty(self):
        successor = ROOT / "research/adaptive-engines/v23-full-package-qualification"
        manifest = json.loads((successor / "MANIFEST.json").read_text(encoding="utf-8"))
        for row in manifest["records_and_rules"] + manifest["source_texts"]:
            self.assertEqual(sha256((ROOT / row["path"]).read_bytes()).hexdigest(),
                             row["sha256"])
        for row in manifest["implementation"]:
            historical = historical_implementation(manifest["implementation_commit"], row)
            self.assertEqual(sha256(historical).hexdigest(), row["sha256"])
        coverage = json.loads((successor / "records/original-minimal-v23-coverage.json")
                              .read_text(encoding="utf-8"))
        self.assertTrue(coverage["supporting"])
        self.assertEqual(coverage["expresses"], [])
        session = fixture(records_dir=successor / "records",
                          rule_paths=tuple(sorted((successor / "rules").glob("*.json"))))
        for name, value in (("OFFEROR_NAME", "ExampleOwner"),
                            ("RELEASE_ID", "release_1"),
                            ("COVERED_ROWS", "src/main.py")):
            session.answer(f"variable:{name}", value)
        session.answer("attestation:original-minimal-v23-authority-attestation",
                       "confirm")
        package = session.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual([row["id"] for row in package["provenance.json"]["clauses"]],
                         ["original-minimal-v23-grant", "original-minimal-v23-risk",
                          "original-minimal-v23-coverage"])
        self.assertIn("Coverage statement\nOfferor: ExampleOwner", package["LICENSE"])

    def test_frozen_candidate_manifest_binds_exact_rules_and_implementation(self):
        manifest = json.loads((ROOT / "research/adaptive-engines/v23-package-candidate"
                               / "CANDIDATE-MANIFEST-v4.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"],
                         "software-commons/v23-package-candidate-manifest-v4")
        rows = manifest["records"] + manifest["rules"]
        for row in rows:
            with self.subTest(path=row["path"]):
                path = ROOT / row["path"]
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), row["sha256"])
                if "text_sha256" in row:
                    record = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(sha256(record["text"].encode("utf-8")).hexdigest(),
                                     row["text_sha256"])
                    self.assertEqual(
                        record["text"].encode("utf-8"),
                        (ROOT / record["source"]["path"]).read_bytes())
        for row in manifest["implementation"]:
            with self.subTest(historical_path=row["path"]):
                historical = historical_implementation(manifest["source_commit"], row)
                self.assertEqual(sha256(historical).hexdigest(), row["sha256"])
        predecessor = manifest["predecessor"]
        self.assertEqual(sha256((ROOT / predecessor["path"]).read_bytes()).hexdigest(),
                         predecessor["sha256"])

    def test_pending_terms_are_shown_on_resume_and_change_only_once_per_context(self):
        from tools.licensing_cli import _preview_pending_terms

        session = fixture()
        session.answer("variable:OFFEROR_NAME", "ExampleOwner")
        session.answer("variable:RELEASE_ID", "release_1")
        session.answer("variable:COVERED_ROWS", "src/main.py")
        question = session.next_question()
        with patch("tools.licensing_cli._preview_generation_choices") as preview:
            shown = _preview_pending_terms(session, question, None)
            self.assertEqual(shown, _preview_pending_terms(session, question, shown))
            preview.assert_called_once_with(session, question, templates_only=True)
            session.revise("variable:RELEASE_ID", "release_2")
            current = session.next_question()
            updated = _preview_pending_terms(session, current, shown)
            self.assertNotEqual(shown, updated)
            self.assertEqual(updated, _preview_pending_terms(session, current, None))
            self.assertEqual(preview.call_count, 3)

    def test_preconfirmation_preview_uses_current_unfilled_templates_only(self):
        from tools.licensing_cli import _preview_generation_choices

        session = fixture()
        session.answer("variable:OFFEROR_NAME", "ExampleOwner")
        session.answer("variable:RELEASE_ID", "release_1")
        session.answer("variable:COVERED_ROWS", "src/main.py")
        question = session.next_question()
        before = session.checkpoint()
        with patch("tools.licensing_cli._print_line") as display:
            package = _preview_generation_choices(session, question)
        self.assertEqual(session.checkpoint(), before)
        self.assertEqual(package, session.package())
        self.assertIsNone(package["LICENSE"])
        lines = [call.args[0] for call in display.call_args_list]
        ids = [row["id"] for row in package["provenance.json"]["clauses"]]
        self.assertEqual(len(ids), 3)
        self.assertEqual([line for line in lines if line.startswith("Template [")],
                         [f"Template [{key}]" for key in ids])
        for key in ids:
            self.assertEqual(lines[lines.index(f"Template [{key}]") + 1],
                             session.library.clauses[key]["text"])
        self.assertIn("{{COVERED_ROWS}}", "\n".join(lines))
        with patch("tools.licensing_cli._print_line") as automatic, patch("tools.licensing_cli._preview_generation") as full:
            _preview_generation_choices(session, question, templates_only=True)
        full.assert_not_called()
        self.assertEqual(session.checkpoint(), before)
        self.assertEqual([call.args[0] for call in automatic.call_args_list],
                         lines[lines.index("Templates for the pending declarations. Fields are unfilled. "
                                           "This preview cannot be installed and confirms nothing."):])
        session.revise("variable:RELEASE_ID", "release_2")
        with patch("tools.licensing_cli._print_line") as stale:
            _preview_generation_choices(session, question)
        self.assertNotIn("Template [", str(stale.call_args_list))
        current = session.next_question()
        with patch.object(ClauseLibrary, "_reuse_current", return_value=False), \
                patch("tools.licensing_cli._print_line") as withdrawn:
            package = _preview_generation_choices(session, current)
        self.assertNotIn("Template [", str(withdrawn.call_args_list))
        self.assertIsNone(package["LICENSE"])

    def test_complete_five_file_preview(self):
        session = fixture()
        session.answer("variable:OFFEROR_NAME", "ExampleOwner")
        session.answer("variable:RELEASE_ID", "release_1")
        session.answer("variable:COVERED_ROWS", "src/main.py\nsrc/util.py")
        pending = session.package()
        self.assertEqual(pending["status"], "incomplete")
        self.assertIsNone(pending["LICENSE"])
        self.assertEqual(session.next_question()["kind"], "attestation")
        basis = session.next_question()["basis_sha256"]
        self.assertNotIn("rendered_fields", pending["license.json"])
        session.answer("attestation:original-minimal-v23-authority-attestation",
                       "confirm")
        package = session.package()
        self.assertEqual(package["status"], "synthetic-test-only")
        self.assertEqual([item["id"] for item in package["review.json"]["risks"]],
                         ["original-minimal-v23-authority-review"])
        self.assertIn("third-party contributions",
                      package["review.json"]["risks"][0]["message"])
        self.assertIn("Coverage statement\nOfferor: ExampleOwner", package["LICENSE"])
        self.assertIn("src/main.py\nsrc/util.py\nUnlisted files", package["LICENSE"])
        source = ROOT / "sces/artifacts/original-minimal-v23"
        expected_coverage = ((source / "03-coverage-template.txt")
                             .read_text(encoding="utf-8")
                             .replace("{{OFFEROR_NAME}}", "ExampleOwner")
                             .replace("{{RELEASE_ID}}", "release_1")
                             .replace("{{COVERED_ROWS}}", "src/main.py\nsrc/util.py"))
        self.assertEqual(package["LICENSE"],
                         (source / "01-grant.txt").read_text(encoding="utf-8") + "\n"
                         + (source / "02-risk.txt").read_text(encoding="utf-8") + "\n"
                         + expected_coverage)
        self.assertEqual(package["license.json"]["attestations"], [
            {"rule_id": "original-minimal-v23-authority-attestation",
             "basis_sha256": basis,
             "answer": "confirm"}])
        self.assertEqual(package["license.json"]["rendered_fields"], {
            "OFFEROR_NAME": "ExampleOwner", "RELEASE_ID": "release_1",
            "COVERED_ROWS": "src/main.py\nsrc/util.py"})
        self.assertIn("  - src/main.py\n  - src/util.py\n", package["summary.txt"])
        from tools.generated_schema import validate_generated_package
        from tools.records import DataError
        altered = json.loads(json.dumps(package))
        altered["license.json"]["rendered_fields"]["COVERED_ROWS"] = "src/other.py"
        with self.assertRaisesRegex(DataError, "rendered fields"):
            validate_generated_package(altered, ROOT)
        with self.assertRaisesRegex(DataError, "license digest"):
            validate_generated_package({**package, "LICENSE": package["LICENSE"] + " "}, ROOT)
        with ZipFile(BytesIO(session.package_archive(allow_synthetic=True))) as archive:
            self.assertEqual(set(archive.namelist()),
                             {"LICENSE", "license.json", "summary.txt",
                              "provenance.json", "review.json"})
            self.assertEqual(archive.read("LICENSE").decode(), package["LICENSE"])

    def test_coverage_errors_explain_repairs_without_echoing_file_names(self):
        session = fixture()
        before = session.checkpoint()
        for value, reason in (
                ("private/z\nprivate/a", "sorted order"),
                ("private/A\nprivate/a", "case is ignored"),
                ("private\nprivate/a", "path 2 uses another listed file"),
                ("private/../a", "path 1 needs a release-relative"),
                ("private/CON.txt", "reserved device"),
                ("private/" + "x" * 1024, "path 1 exceeds"),
                ("\n".join(f"private/{i:05}" for i in range(10001)), "at most")):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ClauseError, reason) as caught:
                    session.answer("variable:COVERED_ROWS", value)
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(session.checkpoint(), before)

    def test_root_path_list_rejects_injection_and_ambiguity(self):
        session = fixture()
        for value in ("../secret", "/absolute", "src\\file", "src/a\n\nInjected",
                      "src/a\nsrc/a", "src/z\nsrc/a", "src/a\r\nInjected",
                      "src/a\nOfferor: Intruder", "src//a", "src\nsrc/main.py",
                      "src\nsrc.a\nsrc/main.py", "README\nreadme",
                      "SRC\nsrc/main.py", "src/A\nsrc/a", "CON",
                      "src/aux.txt", "src/main."):
            with self.subTest(value=value), self.assertRaises((ClauseError, GenerationError)):
                session.answer("variable:COVERED_ROWS", value)
        self.assertEqual(session.package()["status"], "incomplete")
        self.assertIsNone(session.package()["LICENSE"])

    def test_authority_review_rule_requires_the_bounded_grant_choice(self):
        session = fixture()
        session.revise("copyright_grant", "no_preference")
        self.assertNotIn("original-minimal-v23-authority-review",
                         [item.get("id") for item in session.analyze()["risks"]])

    def test_authority_assertion_is_revocable_and_not_inferred_from_names(self):
        session = fixture()
        for name, value in (("OFFEROR_NAME", "ExampleOwner"),
                            ("RELEASE_ID", "release_1"),
                            ("COVERED_ROWS", "src/main.py")):
            session.answer(f"variable:{name}", value)
        session.answer("attestation:original-minimal-v23-authority-attestation",
                       "cannot_confirm")
        self.assertEqual(session.package()["status"], "unsupported")
        self.assertIsNone(session.package()["LICENSE"])
        session.revise("attestation:original-minimal-v23-authority-attestation",
                       "confirm")
        self.assertEqual(session.package()["status"], "synthetic-test-only")
        original = session.package()["license.json"]
        session.revise("variable:COVERED_ROWS", "src/other.py")
        self.assertEqual(session.package()["status"], "incomplete")
        self.assertNotIn("attestations", session.package()["license.json"])
        session.revise("attestation:original-minimal-v23-authority-attestation",
                       "confirm")
        self.assertEqual(session.package()["status"], "synthetic-test-only")
        revised = session.package()["license.json"]
        self.assertEqual(revised["rendered_fields"]["COVERED_ROWS"], "src/other.py")
        self.assertNotEqual(original["attestations"][0]["basis_sha256"],
                            revised["attestations"][0]["basis_sha256"])
        # Public mutable state must not let a caller carry confirmation to a
        # different release inventory outside the answer/revise API.
        session.variables["COVERED_ROWS"] = "src/third.py"
        self.assertEqual(session.package()["status"], "incomplete")
        self.assertIsNone(session.package()["LICENSE"])
        self.assertNotIn("attestations", session.package()["license.json"])

    def test_every_partial_v23_unit_set_is_withheld(self):
        grant_only = ("warranty_disclaimer", "liability_limit")
        risk_and_coverage = (
            "use_software", "commercial_use", "commercial_redistribution",
            "modify_software", "share_modifications", "redistribute_source",
            "redistribute_binary", "copyright_grant",
            "provide_license_text_with_copies")
        risk_only = risk_and_coverage + ("provide_coverage_statement",)
        for omitted in (grant_only, risk_and_coverage, risk_only):
            with self.subTest(omitted=omitted):
                session = fixture()
                session.answer("variable:OFFEROR_NAME", "ExampleOwner")
                session.answer("variable:RELEASE_ID", "release_1")
                session.answer("variable:COVERED_ROWS", "src/main.py")
                for attribute in omitted:
                    session.revise(attribute, "no_preference")
                package = session.package()
                self.assertIsNone(package["LICENSE"])
                self.assertTrue(any(
                    row.get("kind") == "incomplete-package-profile"
                    for row in package["review.json"]["unsupported_provisions"]))

    def test_single_and_pair_decision_omissions_cannot_leave_a_partial_license(self):
        decisions = (
            "use_software", "commercial_use", "commercial_redistribution",
            "modify_software", "share_modifications", "redistribute_source",
            "redistribute_binary", "copyright_grant",
            "provide_coverage_statement", "provide_license_text_with_copies",
            "warranty_disclaimer", "liability_limit",
        )
        for count in (1, 2):
            for omitted in combinations(decisions, count):
                with self.subTest(omitted=omitted):
                    session = fixture()
                    for attribute in omitted:
                        session.revise(attribute, "no_preference")
                    session.answer("variable:OFFEROR_NAME", "ExampleOwner")
                    session.answer("variable:RELEASE_ID", "release_1")
                    session.answer("variable:COVERED_ROWS", "src/main.py")
                    package = session.package()
                    self.assertIsNone(package["LICENSE"])
                    self.assertNotEqual(package["status"], "synthetic-test-only")
                    self.assertTrue(package["review.json"]["unsupported_provisions"])


if __name__ == "__main__":
    unittest.main()
